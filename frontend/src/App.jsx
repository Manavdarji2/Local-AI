import React, { useState, useEffect, useCallback } from 'react';
import './App.css';
import ChatBox from './components/ChatBox';
import Sidebar from './components/Sidebar';

function App() {
  const [currentSessionId, setCurrentSessionId] = useState(null);
  const [sidebarRefreshKey, setSidebarRefreshKey] = useState(0);
  // Live title map: sessionId → title (patched instantly on title_update)
  const [sessionTitles, setSessionTitles] = useState({});

  useEffect(() => {
    // Expose globalrefresh for ChatBox → Sidebar communication
    window.triggerSidebarRefresh = () => {
      setSidebarRefreshKey(prev => prev + 1);
    };
    return () => { delete window.triggerSidebarRefresh; };
  }, []);

  const handleNewChat = () => {
    setCurrentSessionId(null);
  };

  // Called by ChatBox when the backend sends a title_update event
  const handleTitleUpdate = useCallback((sessionId, title) => {
    setSessionTitles(prev => ({ ...prev, [sessionId]: title }));
    // Also re-fetch sidebar so the title persists after navigation
    setSidebarRefreshKey(prev => prev + 1);
  }, []);

  return (
    <div className="app-container">
      <Sidebar
        currentSessionId={currentSessionId}
        onSelectSession={setCurrentSessionId}
        onNewChat={handleNewChat}
        refreshKey={sidebarRefreshKey}
        liveTitles={sessionTitles}
      />
      <main className="main-content">
        <ChatBox
          sessionId={currentSessionId}
          onSessionUpdate={setCurrentSessionId}
          onTitleUpdate={handleTitleUpdate}
        />
      </main>
    </div>
  );
}

export default App;
