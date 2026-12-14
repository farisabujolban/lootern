import { StrictMode } from 'react'
import { createRoot } from 'react-dom/client'
import './index.css'
import App from './App.tsx'
import Documents from './Documents.tsx'

const showResetChatButton =
    document.querySelector<HTMLMetaElement>(
        'meta[name="lootern-show-reset-chat-button"]',
    )?.content === 'true'

createRoot(document.getElementById('root')!).render(
    <StrictMode>
        {window.location.pathname === '/documents' ? (
            <Documents />
        ) : (
            <App showResetChatButton={showResetChatButton} />
        )}
    </StrictMode>,
)
