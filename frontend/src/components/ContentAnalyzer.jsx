import React, { useState } from 'react';
import { Search, List, Activity, Sparkles, Loader2 } from 'lucide-react';
import { analysisService } from '../services/api';

const ContentAnalyzer = () => {
    const [content, setContent] = useState('');
    const [isAnalyzing, setIsAnalyzing] = useState(false);
    const [result, setResult] = useState(null);

    const handleAnalyze = async () => {
        if (!content.trim() || isAnalyzing) return;

        setIsAnalyzing(true);
        setResult(null);

        try {
            const data = await analysisService.analyzeContent(content);
            setResult(data);
        } catch (error) {
            console.error("Analysis error:", error);
            setResult({
                summary: "Error connecting to AI. Please ensure the backend is running.",
                key_points: [],
                sentiment: "Error"
            });
        } finally {
            setIsAnalyzing(false);
        }
    };

    const getSentimentBadge = (sentiment) => {
        const s = sentiment?.toLowerCase() || '';
        if (s.includes('positive')) return 'positive';
        if (s.includes('negative')) return 'negative';
        return 'neutral';
    };

    return (
        <div className="analyzer-container">
            <div className="header-wrapper">
                <h1>AI Content Analysis</h1>
                <p>Paste any article, document, or email for instantaneous insights and sentiment tracking.</p>
            </div>

            <div className="glass-card">
                <textarea
                    className="super-input"
                    placeholder="Drop your text here to let the AI work its magic..."
                    value={content}
                    onChange={(e) => setContent(e.target.value)}
                />

                <button
                    className="btn-primary"
                    onClick={handleAnalyze}
                    disabled={!content.trim() || isAnalyzing}
                >
                    {isAnalyzing ? (
                        <><Loader2 size={22} className="spin" /> Processing AI Insights...</>
                    ) : (
                        <><Sparkles size={22} /> Analyze Content</>
                    )}
                </button>
            </div>

            {result && (
                <div className="results-grid">
                    <div className="result-card glass-panel">
                        <div className="result-header">
                            <div className="icon-box"><Search size={24} /></div>
                            <h3>Executive Summary</h3>
                        </div>
                        <div className="result-content">
                            <p>{result.summary}</p>
                        </div>
                    </div>

                    <div className="result-card glass-panel">
                        <div className="result-header">
                            <div className="icon-box"><List size={24} /></div>
                            <h3>Key Takeaways</h3>
                        </div>
                        <ul className="styled-list">
                            {result.key_points && result.key_points.map((pt, i) => (
                                <li key={i}>{pt}</li>
                            ))}
                        </ul>
                    </div>

                    <div className="result-card glass-panel">
                        <div className="result-header">
                            <div className="icon-box"><Activity size={24} /></div>
                            <h3>Overall Sentiment</h3>
                        </div>
                        <div className={`badge ${getSentimentBadge(result.sentiment)}`}>
                            {result.sentiment}
                        </div>
                    </div>
                </div>
            )}
        </div>
    );
};

export default ContentAnalyzer;
