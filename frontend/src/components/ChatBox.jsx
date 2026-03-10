import React, { useState, useEffect, useRef } from 'react';
import { default as ReactMarkdown } from 'react-markdown';
import {
    Send, User, BrainCircuit, Loader2, Sparkles,
    Paperclip, X, FileText, Image as ImageIcon,
    Globe, Calendar, ChevronDown, ChevronUp
} from 'lucide-react';
import { chatService } from '../services/api';

const SUGGESTIONS = [
    "🗞️ What's happening in AI today?",
    "📈 Latest tech news this week",
    "Write a Python script to parse CSV files",
    "Explain quantum computing in simple terms"
];

// Formatted today date for the header badge
const TODAY_DATE = new Date().toLocaleDateString('en-US', {
    weekday: 'short', year: 'numeric', month: 'short', day: 'numeric'
});

// ── Tool detection helper ─────────────────────────────────────────────────────
const detectToolUsed = (steps) => {
    if (!steps || steps.length === 0) return null;
    const joined = steps.join(' ');
    if (joined.includes('SEARCH ') || joined.includes('🔍')) return 'search';
    if (joined.includes('CALCULATE ') || joined.includes('🧮')) return 'calculator';
    if (joined.includes('EXECUTE ') || joined.includes('💻')) return 'code';
    if (joined.includes('MEMORY ') && joined.includes('Step 3')) return 'memory';
    return null;
};

const TOOL_META = {
    search: { icon: '🔍', label: 'Web Search' },
    calculator: { icon: '🧮', label: 'Calculator' },
    code: { icon: '💻', label: 'Code Executor' },
    memory: { icon: '🧠', label: 'Memory Retrieval' },
};

// ── Thinking Panel Component ──────────────────────────────────────────────────
const ThinkingPanel = ({ steps = [], isLive, usedTool }) => {
    const [expanded, setExpanded] = useState(true);

    // Auto-collapse 1.2s after AI finishes thinking
    useEffect(() => {
        if (!isLive && steps && steps.length > 0) {
            const timer = setTimeout(() => setExpanded(false), 1200);
            return () => clearTimeout(timer);
        }
    }, [isLive, steps]);

    if (!steps || steps.length === 0) return null;

    const lastStep = steps[steps.length - 1];

    return (
        <div className={`thinking-panel ${isLive ? 'thinking-live' : 'thinking-done'}`}>
            <button
                className="thinking-header"
                onClick={() => setExpanded(e => !e)}
            >
                <span className="thinking-header-left">
                    {isLive
                        ? <Loader2 size={13} className="spin thinking-icon-live" />
                        : <div className="thinking-icon-done">✓</div>
                    }
                    <span className="thinking-label">
                        {isLive ? 'Thinking…' : 'Thought process'}
                    </span>
                    {isLive && (
                        <span className="thinking-current-step">{lastStep}</span>
                    )}
                </span>
                <span className="thinking-toggle">
                    {expanded ? <ChevronUp size={13} /> : <ChevronDown size={13} />}
                </span>
            </button>

            {expanded && (
                <ul className="thinking-steps">
                    {steps.map((step, i) => (
                        <li key={i} className={`thinking-step ${i === steps.length - 1 && isLive ? 'thinking-step-active' : ''}`}>
                            <span className="thinking-step-dot" />
                            {step}
                        </li>
                    ))}
                </ul>
            )}

            {!isLive && usedTool && TOOL_META[usedTool] && (
                <div className="tool-used-badge">
                    <span className="tool-badge-icon">{TOOL_META[usedTool].icon}</span>
                    <span>Used {TOOL_META[usedTool].label} · {TODAY_DATE}</span>
                </div>
            )}
        </div>
    );
};

// ── ChatBox ───────────────────────────────────────────────────────────────────
const ChatBox = ({ sessionId, onSessionUpdate, onTitleUpdate }) => {
    const [messages, setMessages] = useState([]);
    const [input, setInput] = useState('');
    const [selectedFile, setSelectedFile] = useState(null);
    const [isLoading, setIsLoading] = useState(false);
    // Tracks the active session id during a streaming turn
    const activeSessionRef = useRef(null);

    const messagesEndRef = useRef(null);
    const fileInputRef = useRef(null);
    const sessionJustCreatedRef = useRef(null);

    // Load history when session changes
    useEffect(() => {
        if (sessionId) {
            // If this is the session we just created via streaming, 
            // don't reload history as it will overwrite the live state.
            if (sessionJustCreatedRef.current === sessionId) {
                sessionJustCreatedRef.current = null;
                return;
            }

            // Don't interrupt an active stream with a history load
            if (!isLoading) {
                loadHistory(sessionId);
            }
        } else {
            // Reset for new chat
            setMessages([
                { role: 'assistant', content: "Hello! I am your Local AI assistant. How can I help you today?", thinking: [] }
            ]);
        }
        setSelectedFile(null);
    }, [sessionId]);

    const loadHistory = async (id) => {
        try {
            setIsLoading(true);
            const history = await chatService.getHistory(id);
            if (history && history.messages) {
                setMessages(history.messages);
            }
        } catch (error) {
            console.error("Failed to load chat history", error);
        } finally {
            setIsLoading(false);
        }
    };

    useEffect(() => {
        messagesEndRef.current?.scrollIntoView({ behavior: 'smooth' });
    }, [messages]);

    const handleFileSelect = (e) => {
        const file = e.target.files[0];
        if (file) setSelectedFile(file);
        e.target.value = null;
    };

    const removeFile = () => setSelectedFile(null);

    const updateLastMessage = (updates) => {
        setMessages(prev => {
            if (prev.length === 0) return prev;
            const msgs = [...prev];
            msgs[msgs.length - 1] = { ...msgs[msgs.length - 1], ...updates };
            return msgs;
        });
    };

    const handleSend = async (textOverride = null) => {
        const textToSend = textOverride || input.trim();
        if ((!textToSend && !selectedFile) || isLoading) return;

        setInput('');
        const fileToUpload = selectedFile;
        setSelectedFile(null);

        let displayMessage = textToSend;
        if (fileToUpload) {
            displayMessage += `\n\n*(Attached file: ${fileToUpload.name})*`;
        }

        setMessages(prev => [
            ...prev,
            { role: 'user', content: displayMessage },
            { role: 'assistant', content: '', thinking: [], isStreaming: true }
        ]);
        setIsLoading(true);

        try {
            const stream = chatService.sendMessage(textToSend, sessionId, fileToUpload);
            let currentContent = '';
            let currentThinking = [];
            let inThinkBlock = false;
            let tempThinkBuffer = '';

            for await (const event of stream) {
                if (event.type === 'session_id') {
                    activeSessionRef.current = event.content;
                    if (!sessionId) {
                        sessionJustCreatedRef.current = event.content;
                        // Important: Just update ID, don't trigger history load
                        onSessionUpdate(event.content);
                        if (window.triggerSidebarRefresh) window.triggerSidebarRefresh();
                    }
                } else if (event.type === 'title_update') {
                    const sid = activeSessionRef.current || sessionId;
                    if (sid && onTitleUpdate) {
                        onTitleUpdate(sid, event.content);
                    }
                } else if (event.type === 'thinking') {
                    currentThinking = [...currentThinking, event.content];
                    updateLastMessage({ thinking: currentThinking });
                } else if (event.type === 'content') {
                    let newText = event.content;

                    if (!inThinkBlock && newText.includes('<think>')) {
                        inThinkBlock = true;
                        newText = newText.replace('<think>', '');
                    }

                    if (inThinkBlock) {
                        if (newText.includes('</think>')) {
                            inThinkBlock = false;
                            const parts = newText.split('</think>');
                            tempThinkBuffer += parts[0];
                            currentThinking = [...currentThinking, tempThinkBuffer.trim()];
                            tempThinkBuffer = '';
                            currentContent += parts.slice(1).join('</think>');
                        } else {
                            tempThinkBuffer += newText;
                            // Show live thinking
                            updateLastMessage({ thinking: [...currentThinking, tempThinkBuffer + "..."] });
                        }
                    } else {
                        currentContent += newText;
                    }

                    if (!inThinkBlock) {
                        updateLastMessage({
                            content: currentContent,
                            thinking: currentThinking
                        });
                    }
                } else if (event.type === 'error') {
                    updateLastMessage({
                        content: currentContent + `\n\n**Error:** ${event.content}`
                    });
                }
            }

            // Mark streaming done
            updateLastMessage({ isStreaming: false });

        } catch (error) {
            console.error("Chat error:", error);
            updateLastMessage({
                role: 'assistant',
                content: 'Error: Cannot connect to the local AI backend. Please ensure the server is running.',
                isStreaming: false
            });
        } finally {
            setIsLoading(false);
        }
    };

    const handleKeyDown = (e) => {
        if (e.key === 'Enter' && !e.shiftKey) {
            e.preventDefault();
            handleSend();
        }
    };

    const getFileIcon = (fileName) => {
        if (!fileName) return <FileText size={16} />;
        const ext = fileName.split('.').pop().toLowerCase();
        if (['jpg', 'jpeg', 'png', 'webp', 'gif'].includes(ext)) return <ImageIcon size={16} />;
        return <FileText size={16} />;
    };

    return (
        <div className="chat-wrapper">
            {/* Date badge header */}
            <div className="chat-header-bar">
                <span className="date-badge">
                    <Calendar size={12} style={{ marginRight: '4px', verticalAlign: 'middle' }} />
                    {TODAY_DATE}
                </span>
            </div>

            <div className="chat-messages">
                {messages.map((msg, index) => {
                    const isLastMsg = index === messages.length - 1;
                    const isLiveAssistant = isLastMsg && msg.role === 'assistant' && msg.isStreaming;
                    const msgToolUsed = detectToolUsed(msg.thinking);

                    return (
                        <div key={index} className={`chat-bubble-container ${msg.role}`}>
                            <div className={`avatar-bubble ${msg.role}`}>
                                {msg.role === 'user' ? <User size={20} /> : <BrainCircuit size={20} />}
                            </div>
                            <div className="message-card">
                                {/* Thinking panel — only for assistant */}
                                {msg.role === 'assistant' && (
                                    <ThinkingPanel
                                        steps={msg.thinking}
                                        isLive={isLiveAssistant}
                                        usedTool={msgToolUsed}
                                    />
                                )}

                                {/* Init spinner before first thinking step */}
                                {isLiveAssistant && (!msg.thinking || msg.thinking.length === 0) && !msg.content && (
                                    <div className="thinking-init">
                                        <Loader2 size={14} className="spin" />
                                        <span>Thinking…</span>
                                    </div>
                                )}

                                <div className={`markdown-body ${msg.role === 'user' ? 'user-msg' : ''}`}>
                                    <ReactMarkdown>{msg.content || ''}</ReactMarkdown>
                                </div>
                            </div>
                        </div>
                    );
                })}
                <div ref={messagesEndRef} />
            </div>

            <div className="chat-input-area">
                {/* Suggestions for new chats */}
                {messages.length <= 1 && !isLoading && (
                    <div className="suggestions-container">
                        {SUGGESTIONS.map((suggestion, idx) => (
                            <button
                                key={idx}
                                className="suggestion-chip"
                                onClick={() => handleSend(suggestion)}
                            >
                                <Sparkles size={14} style={{ display: 'inline', marginRight: '4px' }} />
                                {suggestion}
                            </button>
                        ))}
                    </div>
                )}

                <div className="chat-input-wrapper">
                    {/* File Preview */}
                    {selectedFile && (
                        <div className="file-preview-area">
                            <div className="file-chip">
                                {getFileIcon(selectedFile.name)}
                                <span className="file-name" style={{ maxWidth: '150px', overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}>
                                    {selectedFile.name}
                                </span>
                                <button className="remove-file" onClick={removeFile} title="Remove attachment">
                                    <X size={14} />
                                </button>
                            </div>
                        </div>
                    )}

                    <div className="input-row">
                        <input
                            type="file"
                            ref={fileInputRef}
                            style={{ display: 'none' }}
                            onChange={handleFileSelect}
                            accept=".pdf,.docx,.doc,.txt,.png,.jpg,.jpeg,.webp"
                        />
                        <button
                            className="attach-btn"
                            onClick={() => fileInputRef.current?.click()}
                            title="Attach file or image"
                        >
                            <Paperclip size={20} />
                        </button>

                        <textarea
                            className="chat-textarea"
                            placeholder="Message Local AI…"
                            value={input}
                            onChange={(e) => setInput(e.target.value)}
                            onKeyDown={handleKeyDown}
                            rows={1}
                        />

                        <button
                            className="chat-send-btn"
                            onClick={() => handleSend()}
                            disabled={(!input.trim() && !selectedFile) || isLoading}
                        >
                            {isLoading ? <Loader2 size={18} className="spin" /> : <Send size={18} />}
                        </button>
                    </div>
                </div>
            </div>
        </div>
    );
};

export default ChatBox;
