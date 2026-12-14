import { useCallback, useState } from 'react'
import type { FormEventHandler, ReactNode, RefObject } from 'react'
import type { ThinkingLevel } from '@/api'
import type { EditorView } from '@codemirror/view'
import { safePrefix } from '@/lib/editor/input-extensions'
import { LiveWaveform } from '@/components/elevenlabs-ui/live-waveform'
import { VoiceIcon } from './voice-icon'
import { ModelSelector } from '@/components/chat/model-selector'
import { TextInput } from '@/components/ui/text-input'
import {
    InputGroup,
    InputGroupAddon,
    InputGroupButton,
} from '@/components/ui/input-group'

type QuestionFormProps = {
    editorRef: RefObject<EditorView | null>
    message: string
    context?: string
    pending: boolean
    thinkingLevel: ThinkingLevel
    thinkingLevelLocked: boolean
    onThinkingLevelChange: (level: ThinkingLevel) => void
    disabled?: boolean
    onMessageChange: (message: string) => void
    onSubmit: FormEventHandler<HTMLFormElement>
    handsFree?: ReactNode
    dictation?: 'Starting microphone' | 'Recording' | 'Transcribing' | null
    dictationStream?: MediaStream | null
    onDictate?: (insert: (transcript: string) => void) => void
    onCancelDictation?: () => void
}

export function QuestionForm({
    editorRef,
    message,
    context = 'Each question is independent.',
    pending,
    thinkingLevel,
    thinkingLevelLocked,
    onThinkingLevelChange,
    disabled = false,
    onMessageChange,
    onSubmit,
    handsFree,
    dictation,
    dictationStream,
    onDictate,
    onCancelDictation,
}: QuestionFormProps) {
    const blocked = pending || disabled

    const [grammarControls, setGrammarControls] =
        useState<HTMLDivElement | null>(null)

    const onEditor = useCallback(
        (view: EditorView | null) => {
            editorRef.current = view
        },
        [editorRef],
    )

    const sendBlocked = blocked || !!dictation

    function insertTranscript(transcript: string) {
        const view = editorRef.current

        if (!view || view.state.readOnly) return
        const { head } = view.state.selection.main
        const before = view.state.doc.sliceString(0, head)
        const after = view.state.doc.sliceString(head)

        const text = [
            before && !/\s$/u.test(before) ? ' ' : '',
            transcript,
            after && !/^\s/u.test(after) ? ' ' : '',
        ].join('')

        const insert = safePrefix(text, 4000 - view.state.doc.length)
        view.dispatch({
            changes: { from: head, insert },
            selection: { anchor: head + insert.length },
            userEvent: 'input.type',
        })
        view.focus()
    }

    return (
        <form
            className="shrink-0"
            onSubmit={(event) => {
                if (sendBlocked || !message.trim() || message.length > 4000) {
                    event.preventDefault()

                    return
                }

                onSubmit(event)
            }}
        >
            <span className="sr-only" id="message-label">
                Your question
            </span>
            <InputGroup className="rounded-2xl border-panel-border bg-panel">
                <TextInput
                    onEditor={onEditor}
                    className="text-base text-question [--text-input-min-height:68px] [--text-input-padding:12px_16px_4px]"
                    scrollFade
                    id="message"
                    aria-labelledby="message-label"
                    aria-describedby="question-context"
                    value={message}
                    placeholder="Ask about Steam games..."
                    maxLength={4000}
                    onChange={onMessageChange}
                    grammar={{ enabled: true }}
                    grammarControlsContainer={grammarControls}
                    disabled={blocked}
                    required
                />
                {dictation === 'Recording' && dictationStream && (
                    <InputGroupAddon align="block-end" className="py-0">
                        <LiveWaveform stream={dictationStream} />
                    </InputGroupAddon>
                )}
                <InputGroupAddon
                    align="block-end"
                    className="gap-2 max-[500px]:gap-1 max-[500px]:px-1.5 max-[360px]:px-1"
                >
                    <div className="shrink-0" ref={setGrammarControls} />
                    <div className="ml-auto flex min-w-0 items-center justify-end gap-2 max-[500px]:gap-1 max-[360px]:gap-0.5">
                        <ModelSelector
                            disabled={blocked || thinkingLevelLocked}
                            level={thinkingLevel}
                            onLevelChange={onThinkingLevelChange}
                        />
                        {handsFree}
                        {onDictate && (
                            <InputGroupButton
                                type="button"
                                aria-label={
                                    dictation === 'Recording'
                                        ? 'Finish dictation'
                                        : 'Dictate into composer'
                                }
                                title={
                                    dictation === 'Recording'
                                        ? 'Finish dictation'
                                        : 'Dictate into composer'
                                }
                                disabled={
                                    blocked ||
                                    (!!dictation && dictation !== 'Recording')
                                }
                                onClick={() => onDictate(insertTranscript)}
                            >
                                <VoiceIcon
                                    kind={
                                        dictation === 'Recording'
                                            ? 'stop'
                                            : 'mic'
                                    }
                                />
                            </InputGroupButton>
                        )}
                        {dictation && (
                            <InputGroupButton
                                type="button"
                                onClick={onCancelDictation}
                            >
                                Cancel dictation
                            </InputGroupButton>
                        )}
                        <InputGroupButton
                            className="h-9 shrink-0 cursor-pointer rounded-lg px-3"
                            variant="default"
                            size="sm"
                            disabled={
                                sendBlocked ||
                                !message.trim() ||
                                message.length > 4000
                            }
                            type="submit"
                        >
                            {pending ? 'Working…' : 'Ask Lootern'}
                        </InputGroupButton>
                    </div>
                </InputGroupAddon>
            </InputGroup>
            <p
                id="question-context"
                className="mt-2 px-1 text-xs text-muted-foreground"
            >
                {context}
            </p>
        </form>
    )
}
