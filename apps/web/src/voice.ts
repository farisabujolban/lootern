import { z } from 'zod'
import { useEffect, useRef, useState } from 'react'
import type { Room } from 'livekit-client'
import { apiErrorSchema } from './api'
import type { Handle } from './api'

const topic = 'lootern.voice'

const roomSchema = z.object({
    url: z.string(),
    token: z.string(),
    room: z.string(),
    worker: z.string(),
})

const eventSchema = z.object({
    kind: z.enum([
        'listening',
        'transcribing',
        'thinking',
        'speaking',
        'transcript',
        'settled',
        'error',
    ]),
    submission_id: z.string().optional(),
    text: z.string().optional(),
    message: z.string().optional(),
})

const settingsSchema = z.object({ enabled: z.boolean() })
const transcriptSchema = z.object({ transcript: z.string().min(1) })

type Operation = {
    cancel: AbortController
    cleanup?: () => void
    release?: (reconcile: boolean) => Promise<boolean>
    finish?: () => void
}

type VoiceStatus =
    | 'Connecting'
    | 'Listening'
    | 'Transcribing'
    | 'Waiting for answer'
    | 'Speaking'

type Callbacks = {
    transcript: (id: string, text: string) => number | null
    settled: (message?: string) => Promise<void>
    expired: (message: string) => void
}

function roomPath(handle: Handle) {
    return `/api/conversations/${encodeURIComponent(handle.conversation_id)}/voice`
}

async function voiceFetch(path: string, init: RequestInit) {
    const response = await fetch(path, init)

    if (!response.ok) throw new Error('Speech service unavailable')

    return response
}

function stopTracks(stream: MediaStream) {
    for (const track of stream.getTracks()) track.stop()
}

export function useVoice(createRoom?: () => Room) {
    const operation = useRef<Operation | null>(null)
    const releaseRoom = useRef<Operation['release']>(undefined)
    const releasing = useRef<Promise<boolean> | null>(null)

    const [releaseState, setReleaseState] = useState<
        'stopping' | 'failed' | null
    >(null)

    const [enabled, setEnabled] = useState(false)
    const [status, setStatus] = useState<VoiceStatus | null>(null)

    const [dictation, setDictation] = useState<
        'Starting microphone' | 'Recording' | 'Transcribing' | null
    >(null)

    const [dictationStream, setDictationStream] = useState<MediaStream | null>(
        null,
    )

    const [reading, setReading] = useState<string | null>(null)
    const [error, setError] = useState('')

    function stop() {
        const active = operation.current
        operation.current = null
        active?.cancel.abort()
        active?.cleanup?.()
        setStatus(null)
        setDictation(null)
        setDictationStream(null)
        setReading(null)

        releaseRoom.current ??= active?.release

        if (releasing.current) return releasing.current
        const release = releaseRoom.current

        if (!release) return
        setReleaseState('stopping')
        releasing.current = release(true)
            .then((canContinue) => {
                releaseRoom.current = undefined
                setReleaseState(null)

                return canContinue
            })
            .catch(() => {
                setReleaseState('failed')

                return false
            })
            .finally(() => {
                releasing.current = null
            })

        return releasing.current
    }

    function begin() {
        void stop()
        setError('')
        const active: Operation = { cancel: new AbortController() }
        operation.current = active

        return active
    }

    function fail(active: Operation, message: string) {
        if (operation.current !== active) return
        void stop()
        setError(message)
    }

    useEffect(() => {
        const cancel = new AbortController()
        void voiceFetch('/api/voice', { signal: cancel.signal })
            .then(async (response) =>
                settingsSchema.parse(await response.json()),
            )
            .then((settings) => setEnabled(settings.enabled))
            .catch(() => {})

        return () => {
            cancel.abort()
            const active = operation.current
            operation.current = null
            active?.cancel.abort()
            active?.cleanup?.()
            void active?.release?.(false).catch(() => {})
        }
    }, [])

    async function handsFree(handle: Handle, callbacks: Callbacks) {
        const active = begin()
        setStatus('Connecting')
        const headers = { Authorization: `Bearer ${handle.capability}` }
        const path = roomPath(handle)
        let room: Room | undefined
        let audio: HTMLMediaElement | undefined
        let detachAudio: (() => void) | undefined
        let submitted: string | undefined
        let reconciling: Promise<void> | undefined
        let queued: string | undefined
        let microphonePublished = false

        function ready() {
            if (!microphonePublished || !audio || operation.current !== active)
                return
            clearTimeout(releaseTimer)
            setStatus('Listening')
        }

        active.cleanup = () => {
            clearTimeout(releaseTimer)
            detachAudio?.()
            detachAudio = undefined
            audio = undefined

            if (room) {
                for (const publication of room.localParticipant.audioTrackPublications.values())
                    publication.track?.stop()
                void room.disconnect().catch(() => {})
            }
        }

        const releaseTimer = setTimeout(
            () =>
                fail(
                    active,
                    'Voice connection timed out. Try again or continue typing.',
                ),
            15_000,
        )

        try {
            const { Room, RoomEvent, Track } = await import('livekit-client')

            if (operation.current !== active) return

            // Keep the response available for cleanup if the user stops while dispatch is in flight.
            const dispatch = voiceFetch(path, {
                method: 'POST',
                headers,
                signal: AbortSignal.timeout(8_000),
            }).then(async (response) => roomSchema.parse(await response.json()))

            active.release = async (reconcile) => {
                const session = await dispatch.catch(() => undefined)

                if (!session) return true

                const response = await fetch(
                    `${path}/${encodeURIComponent(session.room)}`,
                    {
                        method: 'DELETE',
                        headers,
                        keepalive: true,
                        signal: AbortSignal.timeout(8_000),
                    },
                )

                if (response.status === 404) {
                    const failure = apiErrorSchema.safeParse(
                        await response.json(),
                    )

                    if (
                        failure.success &&
                        failure.data.error.code === 'conversation_unavailable'
                    ) {
                        if (reconcile) {
                            setError('')
                            callbacks.expired(failure.data.error.message)
                        }

                        return false
                    }
                }

                if (!response.ok) throw new Error('Speech service unavailable')

                // Revocation prevents a late worker POST from reserving a turn.
                if (submitted && reconcile) {
                    submitted = undefined
                    void callbacks.settled()
                }

                return true
            }

            const session = await dispatch

            if (operation.current !== active) return

            const worker = session.worker
            const connection = createRoom ? createRoom() : new Room()
            room = connection

            function acknowledge(id: string, text: string) {
                const revision = callbacks.transcript(id, text)

                if (revision !== null) {
                    submitted = id
                    setError('')
                }

                const receipt = JSON.stringify({
                    submission_id: id,
                    expected_revision: revision,
                })

                void connection.localParticipant
                    .publishData(new TextEncoder().encode(receipt), {
                        reliable: true,
                        topic,
                        destinationIdentities: [worker],
                    })
                    .catch(() =>
                        fail(
                            active,
                            'Voice disconnected before the question could be sent.',
                        ),
                    )
            }

            connection
                .on(RoomEvent.TrackSubscribed, (track, _, participant) => {
                    if (
                        operation.current !== active ||
                        participant.identity !== worker ||
                        track.kind !== Track.Kind.Audio
                    )
                        return
                    detachAudio?.()
                    const element = track.attach()
                    element.setAttribute('aria-hidden', 'true')
                    element.muted = true
                    document.body.append(element)
                    audio = element
                    detachAudio = () => {
                        track.detach(element)
                        element.remove()
                    }

                    ready()
                })
                .on(RoomEvent.Reconnecting, () => {
                    if (operation.current === active) setStatus('Connecting')
                })
                .on(RoomEvent.Reconnected, ready)
                .on(RoomEvent.Disconnected, () =>
                    fail(
                        active,
                        'Voice disconnected. Start voice again or continue typing.',
                    ),
                )
                .on(RoomEvent.ParticipantDisconnected, (participant) => {
                    if (participant.identity === worker)
                        fail(
                            active,
                            'The voice worker disconnected. Start voice again or continue typing.',
                        )
                })
                .on(RoomEvent.AudioPlaybackStatusChanged, () => {
                    if (!connection.canPlaybackAudio)
                        fail(
                            active,
                            'The browser blocked voice playback. Start voice again or continue typing.',
                        )
                })
                .on(
                    RoomEvent.DataReceived,
                    (data, participant, _, receivedTopic) => {
                        if (
                            operation.current !== active ||
                            participant?.identity !== worker ||
                            receivedTopic !== topic
                        )
                            return
                        let event

                        try {
                            event = eventSchema.parse(
                                JSON.parse(new TextDecoder().decode(data)),
                            )
                        } catch {
                            return
                        }

                        switch (event.kind) {
                            case 'listening':
                                if (audio) audio.muted = true
                                clearTimeout(releaseTimer)
                                setStatus('Listening')
                                break
                            case 'transcribing':
                                setStatus('Transcribing')
                                break
                            case 'thinking':
                                setStatus('Waiting for answer')
                                break
                            case 'speaking':
                                if (audio) audio.muted = false
                                setStatus('Speaking')
                                break
                            case 'error':
                                setError(
                                    event.message ?? 'Voice failed. Try again.',
                                )
                                break
                            case 'transcript': {
                                const { submission_id: id, text } = event

                                if (!id || !text) break

                                if (reconciling) {
                                    queued = id
                                    void reconciling.then(() => {
                                        if (
                                            operation.current !== active ||
                                            queued !== id
                                        )
                                            return
                                        queued = undefined
                                        acknowledge(id, text)
                                    })
                                } else {
                                    acknowledge(id, text)
                                }

                                break
                            }

                            case 'settled': {
                                if (queued && event.submission_id === queued) {
                                    queued = undefined
                                    setError(
                                        event.message ??
                                            'Voice question could not be sent. Try again.',
                                    )
                                    break
                                }

                                if (
                                    !submitted ||
                                    event.submission_id !== submitted
                                )
                                    break
                                submitted = undefined
                                reconciling = callbacks.settled(event.message)
                                void reconciling.then(() => {
                                    reconciling = undefined
                                })
                                break
                            }
                        }
                    },
                )
            await connection.connect(session.url, session.token)

            if (operation.current !== active) {
                await connection.disconnect()

                return
            }

            await connection.startAudio()
            await connection.localParticipant.setMicrophoneEnabled(
                true,
                { echoCancellation: true },
                { dtx: false },
            )

            if (operation.current !== active) {
                await connection.disconnect()

                return
            }

            microphonePublished = true
            ready()
        } catch (cause) {
            fail(
                active,
                cause instanceof DOMException &&
                    cause.name === 'NotAllowedError'
                    ? 'Microphone permission was denied. Allow access or continue typing.'
                    : 'Could not start voice. Check the microphone and connection, or continue typing.',
            )
        }
    }

    async function dictate(insert: (transcript: string) => void) {
        if (dictation === 'Recording') {
            operation.current?.finish?.()

            return
        }

        const active = begin()
        setDictation('Starting microphone')

        try {
            const stream = await navigator.mediaDevices.getUserMedia({
                audio: true,
            })

            if (operation.current !== active) {
                stopTracks(stream)

                return
            }

            // Register cleanup before constructing the recorder, which can throw.
            active.cleanup = () => stopTracks(stream)
            const recorder = new MediaRecorder(stream)
            const chunks: Blob[] = []
            const timer = setTimeout(() => active.finish?.(), 19_000)
            active.cleanup = () => {
                clearTimeout(timer)

                if (recorder.state !== 'inactive') recorder.stop()
                stopTracks(stream)
            }

            active.finish = () => {
                if (recorder.state === 'inactive') return
                clearTimeout(timer)
                setDictation('Transcribing')
                recorder.stop()
                stopTracks(stream)
            }

            recorder.ondataavailable = (event) => chunks.push(event.data)
            recorder.onerror = () =>
                fail(
                    active,
                    'The microphone stopped recording. Your draft is still available.',
                )
            recorder.onstop = () => {
                if (operation.current !== active) return
                setDictation('Transcribing')
                void voiceFetch('/api/voice/dictate', {
                    method: 'POST',
                    body: new Blob(chunks, { type: recorder.mimeType }),
                    signal: AbortSignal.any([
                        active.cancel.signal,
                        AbortSignal.timeout(60_000),
                    ]),
                })
                    .then(async (response) =>
                        transcriptSchema.parse(await response.json()),
                    )
                    .then(({ transcript }) => {
                        if (operation.current !== active) return
                        insert(transcript)
                        void stop()
                    })
                    .catch(() =>
                        fail(
                            active,
                            'Could not transcribe the recording. Your draft is still available.',
                        ),
                    )
            }

            recorder.start()
            setDictationStream(stream)
            setDictation('Recording')
        } catch {
            fail(
                active,
                'Could not use the microphone. Check permission or continue typing.',
            )
        }
    }

    async function read(id: string, answer: string) {
        if (reading === id) {
            void stop()

            return
        }

        const active = begin()
        setReading(id)

        try {
            const audio = new AudioContext()
            active.cleanup = () => void audio.close().catch(() => {})
            await audio.resume()

            if (operation.current !== active) return

            const response = await voiceFetch('/api/voice/read?stream=true', {
                method: 'POST',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify({ answer }),
                signal: active.cancel.signal,
            })

            if (!response.body) throw new Error('Missing reply audio')
            const reader = response.body.getReader()
            let nextTime = 0
            let lastSource: AudioBufferSourceNode | undefined
            let trailingByte: number | undefined

            try {
                while (operation.current === active) {
                    const { done, value } = await reader.read()

                    if (done || operation.current !== active) break
                    let bytes = value

                    // HTTP chunks can split a 16-bit PCM sample across reads.
                    if (trailingByte !== undefined) {
                        bytes = new Uint8Array(value.length + 1)
                        bytes[0] = trailingByte
                        bytes.set(value, 1)
                    }

                    trailingByte = bytes.length % 2 ? bytes.at(-1) : undefined
                    const samples = Math.floor(bytes.length / 2)

                    if (!samples) continue
                    const pcm = new DataView(bytes.buffer, bytes.byteOffset)
                    const buffer = audio.createBuffer(1, samples, 24_000)
                    const channel = buffer.getChannelData(0)

                    for (let index = 0; index < samples; index++)
                        channel[index] = pcm.getInt16(index * 2, true) / 32768

                    const source = audio.createBufferSource()
                    source.buffer = buffer
                    source.connect(audio.destination)
                    const start = Math.max(nextTime, audio.currentTime + 0.02)
                    source.start(start)
                    nextTime = start + buffer.duration
                    lastSource = source
                }
            } finally {
                reader.releaseLock()
            }

            if (operation.current !== active) return

            if (!lastSource || trailingByte !== undefined)
                throw new Error('Incomplete reply audio')

            if (audio.currentTime >= nextTime) void stop()
            else
                lastSource.onended = () => {
                    if (operation.current === active) void stop()
                }
        } catch {
            fail(
                active,
                'Could not play this reply. It is still available in chat.',
            )
        }
    }

    return {
        enabled,
        status,
        dictation,
        dictationStream,
        reading,
        error,
        releaseState,
        stop,
        handsFree,
        dictate,
        read,
    }
}
