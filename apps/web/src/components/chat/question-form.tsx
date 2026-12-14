import { useCallback, useState } from 'react'
import type { FormEventHandler, RefObject } from 'react'
import type { ThinkingLevel } from '@/api'
import type { EditorView } from '@codemirror/view'
import { safePrefix } from '@/lib/editor/input-extensions'
import { LiveWaveform } from '@/components/elevenlabs-ui/live-waveform'
import { MaterialSymbol } from '@/components/ui/material-symbol'
import { ModelSelector } from '@/components/chat/model-selector'
import { Button } from '@/components/ui/button'
import { TextInput } from '@/components/ui/text-input'
import {
    InputGroup,
    InputGroupAddon,
    InputGroupButton,
} from '@/components/ui/input-group'

type QuestionFormProps = {
    editorRef: RefObject<EditorView | null>
    message: string
    pending: boolean
    thinkingLevel: ThinkingLevel
    thinkingLevelLocked: boolean
    onThinkingLevelChange: (level: ThinkingLevel) => void
    disabled?: boolean
    onMessageChange: (message: string) => void
    onSubmit: FormEventHandler<HTMLFormElement>
    handsFree?: {
        active: boolean
        releaseState: 'stopping' | 'failed' | null
        onClick: () => void
    }
    dictation?: 'Starting microphone' | 'Recording' | 'Transcribing' | null
    dictationStream?: MediaStream | null
    onDictate?: (insert: (transcript: string) => void) => void
    onCancelDictation?: () => void
}

export function QuestionForm({
    editorRef,
    message,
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
    const sendDisabled = sendBlocked || !message.trim() || message.length > 4000
    const releaseState = handsFree?.releaseState
    const voiceActive = handsFree?.active

    const voiceAction =
        handsFree && (voiceActive || releaseState || (!message && !pending))
            ? handsFree
            : undefined

    const showActionText = !!releaseState || (pending && !voiceActive)

    const actionLabel = voiceActive
        ? 'Stop voice'
        : releaseState === 'failed'
          ? 'Retry stopping voice'
          : releaseState === 'stopping'
            ? 'Stopping voice…'
            : voiceAction
              ? 'Start voice'
              : pending
                ? 'Working…'
                : 'Ask Lootern'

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

    const sendIcon = (
        <MaterialSymbol name="arrow_upward" className="text-white" />
    )

    return (
        <form
            className="shrink-0"
            onSubmit={(event) => {
                if (sendDisabled) {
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
                    value={message}
                    placeholder="Ask Lootern"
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
                <InputGroupAddon align="block-end" className="px-2">
                    <div className="shrink-0" ref={setGrammarControls} />
                    <div className="flex min-w-0 flex-1 items-center gap-2">
                        <ModelSelector
                            disabled={blocked || thinkingLevelLocked}
                            level={thinkingLevel}
                            onLevelChange={onThinkingLevelChange}
                        />
                        {onDictate && (
                            <Button
                                type="button"
                                variant="chat-ghost"
                                size="icon"
                                className={
                                    dictation === 'Recording'
                                        ? 'size-chat-control bg-muted'
                                        : 'size-chat-control'
                                }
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
                                <MaterialSymbol
                                    name={
                                        dictation === 'Recording'
                                            ? 'stop'
                                            : 'mic'
                                    }
                                />
                            </Button>
                        )}
                        {dictation && (
                            <Button
                                type="button"
                                variant="chat-ghost"
                                size="icon"
                                className="size-chat-control bg-secondary"
                                aria-label="Cancel dictation"
                                title="Cancel dictation"
                                onClick={onCancelDictation}
                            >
                                <MaterialSymbol name="close" />
                            </Button>
                        )}
                        {voiceActive && message && (
                            <InputGroupButton
                                type="submit"
                                variant="chat-ghost"
                                size="icon-sm"
                                className="size-chat-control"
                                aria-label="Ask Lootern"
                                title="Ask Lootern"
                                disabled={sendDisabled}
                            >
                                {sendIcon}
                            </InputGroupButton>
                        )}
                        <InputGroupButton
                            className={
                                showActionText
                                    ? 'h-chat-control min-w-0 shrink cursor-pointer rounded-full'
                                    : 'size-chat-control cursor-pointer rounded-full'
                            }
                            variant="default"
                            size={showActionText ? 'sm' : 'icon-sm'}
                            aria-label={actionLabel}
                            title={actionLabel}
                            disabled={
                                voiceAction
                                    ? releaseState === 'stopping' ||
                                      (!releaseState &&
                                          !voiceActive &&
                                          sendBlocked)
                                    : sendDisabled
                            }
                            type={voiceAction ? 'button' : 'submit'}
                            onClick={voiceAction?.onClick}
                            onKeyDown={(event) => {
                                if (voiceActive && event.key === 'Escape')
                                    voiceAction?.onClick()
                            }}
                        >
                            {showActionText ? (
                                <span className="truncate">{actionLabel}</span>
                            ) : voiceActive ? (
                                <MaterialSymbol name="close" />
                            ) : voiceAction ? (
                                <MaterialSymbol
                                    name="graphic_eq"
                                    className="text-white"
                                />
                            ) : (
                                sendIcon
                            )}
                        </InputGroupButton>
                    </div>
                </InputGroupAddon>
            </InputGroup>
        </form>
    )
}
