import axios from 'axios';

const API_BASE_URL = 'http://localhost:8000/api';

const api = axios.create({
    baseURL: API_BASE_URL,
    headers: {
        'Content-Type': 'application/json',
    },
});

export const chatService = {
    sendMessage: async function* (message, sessionId = null, file = null) {
        const formData = new FormData();
        formData.append('message', message);

        if (sessionId) {
            formData.append('session_id', sessionId);
        }

        if (file) {
            formData.append('file', file);
        }

        const response = await fetch(`${API_BASE_URL}/chat`, {
            method: 'POST',
            body: formData,
            headers: {
                'Accept': 'text/event-stream'
            }
        });

        if (!response.ok) {
            throw new Error(`HTTP error! status: ${response.status}`);
        }

        const reader = response.body.getReader();
        const decoder = new TextDecoder('utf-8');
        let buffer = '';

        while (true) {
            const { done, value } = await reader.read();
            if (done) break;

            buffer += decoder.decode(value, { stream: true });

            // SSE items are separated by double newline
            const parts = buffer.split('\n\n');
            // the last part might be incomplete
            buffer = parts.pop() || '';

            for (const part of parts) {
                if (part.startsWith('data: ')) {
                    try {
                        const dataStr = part.slice(6);
                        if (dataStr.trim() !== '') {
                            yield JSON.parse(dataStr);
                        }
                    } catch (e) {
                        console.error('Error parsing SSE data:', e, part);
                    }
                }
            }
        }

        if (buffer.startsWith('data: ')) {
            try {
                const dataStr = buffer.slice(6);
                if (dataStr.trim() !== '') {
                    yield JSON.parse(dataStr);
                }
            } catch (e) {
                console.error('Error parsing final SSE data:', e, buffer);
            }
        }
    },
    getHistory: async (sessionId) => {
        const response = await api.get(`/chat/${sessionId}`);
        return response.data;
    },
    getAllSessions: async () => {
        const response = await api.get('/chats');
        return response.data;
    },
    renameSession: async (sessionId, title) => {
        const response = await api.put(`/chat/${sessionId}`, { title });
        return response.data;
    },
    deleteSession: async (sessionId) => {
        const response = await api.delete(`/chat/${sessionId}`);
        return response.data;
    }
};

export const analysisService = {
    analyzeContent: async (content) => {
        const response = await api.post('/analyze', { content });
        return response.data;
    },
    getAllAnalyses: async () => {
        const response = await api.get('/analyses');
        return response.data;
    }
};
