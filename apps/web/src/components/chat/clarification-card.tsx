import { useEffect, useRef, useState } from 'react'
import { Questionnaire as Q } from '@shadcn/react/questionnaire'
import { Button } from '@/components/ui/button'
import { answerError } from '@/clarification-contract'
import type { Answer, PendingClarification } from '@/clarification-contract'

export function ClarificationCard({
    pending,
    initialAnswers = [],
    disabled,
    onSubmit,
    onDraft,
}: {
    pending: PendingClarification
    initialAnswers?: Answer[]
    disabled: boolean
    onSubmit: (answers: Answer[]) => void
    onDraft: (answers: Answer[]) => void
}) {
    const [answers, setAnswers] = useState<Answer[]>(initialAnswers)
    const [item, setItem] = useState(pending.questions[0].id)
    const [errors, setErrors] = useState(() => new Map<string, string>())
    const form = useRef<HTMLFormElement>(null)
    useEffect(() => {
        form.current
            ?.querySelector<HTMLElement>('fieldset[data-active]')
            ?.focus()
    }, [])
    const current = pending.questions.find((q) => q.id === item)!
    function update(answer: Answer | undefined, id: string) {
        const next = [
            ...answers.filter((a) => a.question_id !== id),
            ...(answer ? [answer] : []),
        ]
        setAnswers(next)
        setErrors((previous) => {
            const next = new Map(previous)
            next.delete(id)
            return next
        })
        onDraft(next)
    }
    function validate() {
        const found = new Map<string, string>(
            pending.questions.flatMap((q) => {
                const error = answerError(
                    q,
                    answers.find((a) => a.question_id === q.id),
                )
                return error ? [[q.id, error]] : []
            }),
        )
        setErrors(found)
        const first = pending.questions.find((q) => found.has(q.id))
        if (first) {
            setItem(first.id)
            requestAnimationFrame(() =>
                form.current
                    ?.querySelector<HTMLElement>(`fieldset[data-active] input`)
                    ?.focus(),
            )
            return false
        }
        return true
    }
    return (
        <section
            aria-label="Clarification questions"
            className="min-w-0 rounded-lg border bg-card p-4 text-card-foreground"
        >
            <h2 className="mb-3 font-semibold">
                A few details before continuing
            </h2>
            <Q.Root
                ref={form}
                items={pending.questions.map((q) => ({
                    name: q.id,
                    required: q.required,
                    choices: q.choices?.map((c) => ({ value: c.id, disabled })),
                }))}
                item={item}
                onItemChange={setItem}
                onKeyDownCapture={(event) => {
                    // Only activating the submit button dispatches answers. The
                    // headless form's Enter shortcut otherwise submits on choices.
                    if (
                        event.key === 'Enter' &&
                        (event.target as HTMLElement).tagName !== 'BUTTON'
                    )
                        event.preventDefault()
                }}
                onSubmitCapture={(event) => {
                    // Skip and Enter can request a form submission internally.
                    // Transport is only invoked by the explicit button below.
                    event.preventDefault()
                    event.stopPropagation()
                }}
            >
                <Q.Progress
                    aria-label="Question progress"
                    className="mb-3 text-sm text-muted-foreground"
                    render={(props, state) => (
                        <div {...props}>
                            Question {state.current} of {state.total}
                        </div>
                    )}
                />
                {pending.questions.map((q) => {
                    const answer = answers.find((a) => a.question_id === q.id)
                    return (
                        <Q.Item
                            key={q.id}
                            name={q.id}
                            required={q.required}
                            multiple={q.kind === 'multiple_choice'}
                            invalid={errors.has(q.id)}
                            className="min-w-0 outline-none focus-visible:ring-2 focus-visible:ring-ring"
                            onStatusChange={(status) => {
                                if (status === 'skipped')
                                    update(
                                        q.allow_skip
                                            ? {
                                                  question_id: q.id,
                                                  skipped: true,
                                                  choice_ids: [],
                                                  text: null,
                                              }
                                            : undefined,
                                        q.id,
                                    )
                            }}
                        >
                            <Q.Title className="mb-2 w-full font-medium wrap-anywhere">
                                {q.prompt}
                            </Q.Title>
                            <Q.Description className="mb-3 text-sm text-muted-foreground">
                                {q.required ? 'Required.' : 'Optional.'}{' '}
                                {q.kind === 'multiple_choice' &&
                                    `Choose ${q.min_selections} to ${q.max_selections} options.`}
                            </Q.Description>
                            <Q.Choices className="grid gap-2">
                                {q.choices?.map((choice) => (
                                    <Q.Choice
                                        key={choice.id}
                                        value={choice.id}
                                        disabled={disabled}
                                        checked={
                                            !answer?.skipped &&
                                            Boolean(
                                                answer?.choice_ids?.includes(
                                                    choice.id,
                                                ),
                                            )
                                        }
                                        className="flex min-w-0 cursor-pointer items-start gap-3 rounded-md border p-3 wrap-anywhere focus-within:ring-2 focus-within:ring-ring data-checked:border-primary"
                                        onChange={(event) =>
                                            update(
                                                {
                                                    question_id: q.id,
                                                    skipped: false,
                                                    text: null,
                                                    choice_ids:
                                                        q.kind ===
                                                        'single_choice'
                                                            ? [choice.id]
                                                            : event.target
                                                                    .checked
                                                              ? [
                                                                    ...(answer?.choice_ids ??
                                                                        []),
                                                                    choice.id,
                                                                ]
                                                              : (answer?.choice_ids?.filter(
                                                                    (id) =>
                                                                        id !==
                                                                        choice.id,
                                                                ) ?? []),
                                                },
                                                q.id,
                                            )
                                        }
                                    >
                                        <Q.ChoiceInput className="mt-1 shrink-0" />
                                        <Q.ChoiceLabel>
                                            {choice.label}
                                        </Q.ChoiceLabel>
                                    </Q.Choice>
                                ))}
                                {q.kind === 'freeform' && (
                                    <Q.Input
                                        aria-label={q.prompt}
                                        disabled={disabled}
                                        value={answer?.text ?? ''}
                                        className="w-full min-w-0 rounded-md border bg-background p-3 outline-none focus-visible:ring-2 focus-visible:ring-ring"
                                        onChange={(event) =>
                                            update(
                                                {
                                                    question_id: q.id,
                                                    text: event.target.value,
                                                    choice_ids: [],
                                                    skipped: false,
                                                },
                                                q.id,
                                            )
                                        }
                                    />
                                )}
                            </Q.Choices>
                            <Q.Error className="mt-2 text-sm text-destructive">
                                {errors.get(q.id) ||
                                    'Choose an answer to continue.'}
                            </Q.Error>
                        </Q.Item>
                    )
                })}
                <div className="mt-4 flex flex-wrap gap-2">
                    <Q.Previous
                        render={<Button variant="outline" />}
                        disabled={disabled}
                    />
                    <Q.Skip
                        render={<Button variant="outline" />}
                        disabled={disabled}
                    >
                        {current.allow_skip ? 'Skip' : 'Leave unanswered'}
                    </Q.Skip>
                    <Q.Next
                        render={<Button variant="outline" />}
                        disabled={disabled}
                        onClick={(event) => {
                            const error = answerError(
                                current,
                                answers.find((a) => a.question_id === item),
                            )
                            if (error) {
                                event.preventDefault()
                                setErrors((errors) =>
                                    new Map(errors).set(item, error),
                                )
                            }
                        }}
                    />
                    <Q.Submit
                        render={<Button />}
                        type="button"
                        disabled={disabled}
                        onClick={(event) => {
                            if (event.detail > 1 || disabled || !validate())
                                return
                            onSubmit(
                                pending.questions.flatMap((q) => {
                                    const a = answers.find(
                                        (a) => a.question_id === q.id,
                                    )
                                    return a ? [a] : []
                                }),
                            )
                        }}
                    >
                        Submit answers
                    </Q.Submit>
                </div>
            </Q.Root>
        </section>
    )
}

export function SubmittedAnswers({
    pending,
    answers,
}: {
    pending: PendingClarification
    answers: Answer[]
}) {
    return (
        <section
            aria-label="Submitted clarification answers"
            className="rounded-lg border p-4 wrap-anywhere"
        >
            <h2 className="mb-2 font-semibold">Submitted answers</h2>
            <dl className="space-y-3">
                {pending.questions.map((q) => {
                    const a = answers.find((a) => a.question_id === q.id)
                    return (
                        <div key={q.id}>
                            <dt className="font-medium">{q.prompt}</dt>
                            <dd className="whitespace-pre-wrap text-muted-foreground">
                                {a?.skipped
                                    ? 'Skipped'
                                    : !a
                                      ? 'Not answered'
                                      : q.kind === 'freeform'
                                        ? a.text
                                        : a.choice_ids
                                              ?.map(
                                                  (id) =>
                                                      q.choices?.find(
                                                          (c) => c.id === id,
                                                      )?.label ?? id,
                                              )
                                              .join(', ')}
                            </dd>
                        </div>
                    )
                })}
            </dl>
        </section>
    )
}
