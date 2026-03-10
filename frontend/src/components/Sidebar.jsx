import React, { useEffect, useState, useRef } from 'react';
import { MessageSquare, Plus, BrainCircuit, Trash2, Pencil, Check, X, Loader2 } from 'lucide-react';
import { chatService } from '../services/api';

const Sidebar = ({ currentSessionId, onSelectSession, onNewChat, refreshKey, liveTitles = {} }) => {
    const [sessions, setSessions] = useState([]);
    const [isLoadingSessions, setIsLoadingSessions] = useState(false);
    const [editingId, setEditingId] = useState(null);
    const [editTitle, setEditTitle] = useState("");
    const editInputRef = useRef(null);

    useEffect(() => {
        loadSessions();
    }, [currentSessionId, refreshKey]);

    useEffect(() => {
        if (editingId && editInputRef.current) {
            editInputRef.current.focus();
        }
    }, [editingId]);

    const loadSessions = async () => {
        try {
            setIsLoadingSessions(true);
            const data = await chatService.getAllSessions();
            setSessions(data || []);
        } catch (error) {
            console.error("Failed to load sessions:", error);
        } finally {
            setIsLoadingSessions(false);
        }
    };

    const getSessionTitle = (session) => {
        // 1. Instant live title from parent state (comes via SSE title_update)
        if (liveTitles[session.id] && liveTitles[session.id] !== 'New Chat') {
            return liveTitles[session.id];
        }
        // 2. Persisted AI title from DB
        if (session.title && session.title !== 'New Chat') {
            return session.title;
        }
        // 3. Fallback while title is generating
        if (session.messages && session.messages.length > 0) {
            const firstUserMsg = session.messages.find(m => m.role === 'user');
            if (firstUserMsg) {
                return firstUserMsg.content.slice(0, 32) + (firstUserMsg.content.length > 32 ? '…' : '');
            }
        }
        return 'New Chat';
    };

    const isTitlePending = (session) => {
        const hasLiveTitle = liveTitles[session.id] && liveTitles[session.id] !== 'New Chat';
        return !hasLiveTitle && session.title === 'New Chat' && session.id === currentSessionId;
    };

    const handleDelete = async (e, id) => {
        e.preventDefault();
        e.stopPropagation();
        if (window.confirm("Are you sure you want to delete this chat?")) {
            try {
                await chatService.deleteSession(id);
                if (currentSessionId === id) {
                    onNewChat();
                } else {
                    loadSessions();
                }
            } catch (error) {
                console.error("Failed to delete session:", error);
            }
        }
    };

    const startEditing = (e, session) => {
        e.preventDefault();
        e.stopPropagation();
        setEditingId(session.id);
        setEditTitle(getSessionTitle(session));
    };

    const cancelEditing = (e) => {
        if (e) { e.preventDefault(); e.stopPropagation(); }
        setEditingId(null);
        setEditTitle("");
    };

    const saveEdit = async (e, id) => {
        if (e) { e.preventDefault(); e.stopPropagation(); }
        if (!editTitle.trim()) { cancelEditing(); return; }
        try {
            await chatService.renameSession(id, editTitle.trim());
            setEditingId(null);
            loadSessions();
        } catch (error) {
            console.error("Failed to rename session:", error);
            cancelEditing();
        }
    };

    const handleEditKeyDown = (e, id) => {
        if (e.key === 'Enter') saveEdit(e, id);
        else if (e.key === 'Escape') cancelEditing(e);
    };

    return (
        <aside className="sidebar">
            <div className="brand">
                <BrainCircuit className="brand-icon" size={24} />
                <h2>Local AI</h2>
            </div>

            <button className="new-chat-btn" onClick={onNewChat}>
                <Plus size={18} />
                New Chat
            </button>

            <div className="history-list">
                <span className="history-title">Recent Chats</span>
                {isLoadingSessions && sessions.length === 0 ? (
                    <div style={{ padding: '1rem', color: 'var(--text-tertiary)', textAlign: 'center' }}>
                        <Loader2 className="spin" size={18} style={{ margin: '0 auto' }} />
                    </div>
                ) : sessions.length === 0 ? (
                    <div style={{ padding: '1rem', color: 'var(--text-tertiary)', fontSize: '0.85rem', textAlign: 'center' }}>
                        No recent chats
                    </div>
                ) : sessions.map((session) => (
                    <div
                        key={session.id}
                        className={`history-item ${currentSessionId === session.id ? 'active' : ''}`}
                        onClick={() => onSelectSession(session.id)}
                        title={getSessionTitle(session)}
                    >
                        <MessageSquare size={16} className="history-icon" />

                        {editingId === session.id ? (
                            <div className="history-text" style={{ display: 'flex', alignItems: 'center', gap: '4px' }}>
                                <input
                                    ref={editInputRef}
                                    type="text"
                                    value={editTitle}
                                    onChange={(e) => setEditTitle(e.target.value)}
                                    onKeyDown={(e) => handleEditKeyDown(e, session.id)}
                                    onClick={(e) => { e.preventDefault(); e.stopPropagation(); }}
                                    style={{
                                        background: 'var(--bg-primary)',
                                        color: 'var(--text-primary)',
                                        border: '1px solid var(--accent-color)',
                                        borderRadius: '4px',
                                        padding: '2px 4px',
                                        width: '100%',
                                        fontSize: '0.85rem'
                                    }}
                                />
                                <button className="action-btn" onClick={(e) => saveEdit(e, session.id)} title="Save">
                                    <Check size={14} />
                                </button>
                                <button className="action-btn" onClick={cancelEditing} title="Cancel">
                                    <X size={14} />
                                </button>
                            </div>
                        ) : (
                            <>
                                <span className="history-text">
                                    {getSessionTitle(session)}
                                    {isTitlePending(session) && (
                                        <Loader2 size={10} className="spin" style={{ marginLeft: '6px', display: 'inline', opacity: 0.5 }} />
                                    )}
                                </span>
                                <div className="history-actions">
                                    <button className="action-btn" onClick={(e) => startEditing(e, session)} title="Rename">
                                        <Pencil size={14} />
                                    </button>
                                    <button className="action-btn delete" onClick={(e) => handleDelete(e, session.id)} title="Delete">
                                        <Trash2 size={14} />
                                    </button>
                                </div>
                            </>
                        )}
                    </div>
                ))}
            </div>
        </aside>
    );
};

export default Sidebar;
