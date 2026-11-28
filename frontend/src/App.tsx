import { useState } from 'react';
import { Sidebar } from './components/layout/Sidebar';
import { Header } from './components/layout/Header';
import { Footer } from './components/layout/Footer';
import { StreamingView } from './features/streaming/StreamingView';
import { ExtractorView } from './features/extractor/ExtractorView';
import { AgentView } from './features/agent/AgentView';
import { RagView } from './features/rag/RagView';
import type { TabId } from './components/layout/NavigationTabs';

export function App() {
  const [activeTab, setActiveTab] = useState<TabId>('rag');
  const [isSidebarCollapsed, setIsSidebarCollapsed] = useState(false);
  const [isMobileSidebarOpen, setIsMobileSidebarOpen] = useState(false);

  return (
    <div className="flex h-screen w-screen overflow-hidden bg-slate-950 text-slate-100 font-sans selection:bg-amber-500/30 selection:text-amber-200">
      {/* Desktop Left Sidebar (Gold Standard Enterprise Layout) */}
      <div className="hidden md:block">
        <Sidebar
          activeTab={activeTab}
          onTabChange={setActiveTab}
          isCollapsed={isSidebarCollapsed}
          onToggleCollapse={() => setIsSidebarCollapsed(!isSidebarCollapsed)}
        />
      </div>

      {/* Mobile Drawer Sidebar Overlay */}
      {isMobileSidebarOpen && (
        <div className="fixed inset-0 z-50 md:hidden flex">
          <div
            className="fixed inset-0 bg-slate-950/80 backdrop-blur-sm"
            onClick={() => setIsMobileSidebarOpen(false)}
          />
          <div className="relative z-10">
            <Sidebar
              activeTab={activeTab}
              onTabChange={(tab) => {
                setActiveTab(tab);
                setIsMobileSidebarOpen(false);
              }}
              isCollapsed={false}
              onToggleCollapse={() => setIsMobileSidebarOpen(false)}
            />
          </div>
        </div>
      )}

      {/* Right Canvas Content Area */}
      <div className="flex-1 flex flex-col h-full min-w-0 overflow-hidden">
        {/* Top Minimal Header */}
        <Header
          activeTab={activeTab}
          onOpenMobileSidebar={() => setIsMobileSidebarOpen(true)}
        />

        {/* Scrollable Work Canvas */}
        <main className="flex-1 overflow-y-auto px-4 sm:px-6 lg:px-8 py-5">
          <div className="max-w-5xl mx-auto w-full">
            {activeTab === 'rag' && <RagView />}
            {activeTab === 'agent' && <AgentView />}
            {activeTab === 'extractor' && <ExtractorView />}
            {activeTab === 'streaming' && <StreamingView />}
          </div>
        </main>

        {/* Slim Corporate Footer */}
        <Footer />
      </div>
    </div>
  );
}

export default App;
