import {
    DropdownMenu,
    DropdownMenuTrigger,
    DropdownMenuContent,
    DropdownMenuLabel,
    DropdownMenuRadioGroup,
    DropdownMenuRadioItem,
} from '@/components/ui/dropdown-menu'
import { InputGroupButton } from '@/components/ui/input-group'

// The only model offered is the app's current GEMINI_MODEL configuration.
const currentModel = {
    id: 'gemini-3.5-flash-lite',
    name: 'Gemini 3.5 Flash-Lite',
}

export function ModelSelector({ disabled }: { disabled: boolean }) {
    return (
        <DropdownMenu modal={false}>
            <DropdownMenuTrigger asChild>
                <InputGroupButton
                    size="sm"
                    className="min-w-0 cursor-pointer text-xs transition-colors"
                    aria-label={`Model: ${currentModel.name}`}
                    disabled={disabled}
                >
                    <span className="truncate">{currentModel.name}</span>
                    <svg
                        aria-hidden="true"
                        width="16"
                        height="16"
                        viewBox="0 0 24 24"
                        fill="none"
                        stroke="currentColor"
                        strokeWidth="2"
                        strokeLinecap="round"
                        strokeLinejoin="round"
                    >
                        <path d="m6 9 6 6 6-6" />
                    </svg>
                </InputGroupButton>
            </DropdownMenuTrigger>
            <DropdownMenuContent align="start" side="top" aria-label="Model">
                <DropdownMenuLabel>Google</DropdownMenuLabel>
                <DropdownMenuRadioGroup value={currentModel.id}>
                    <DropdownMenuRadioItem value={currentModel.id}>
                        {currentModel.name}
                    </DropdownMenuRadioItem>
                </DropdownMenuRadioGroup>
            </DropdownMenuContent>
        </DropdownMenu>
    )
}
