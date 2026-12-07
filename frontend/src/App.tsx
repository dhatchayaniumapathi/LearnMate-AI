import React, { useState, useEffect } from 'react';
import {
  LayoutDashboard,
  Bot,
  Files,
  BookOpen,
  HelpCircle,
  Layers,
  Calendar,
  BarChart3,
  Bell,
  Search,
  Sparkles,
  ArrowRight,
  Clock,
  Flame,
  Brain,
  ChevronRight,
  Activity,
  Menu,
  X,
  LogIn,
  LogOut,
  Loader2,
  AlertTriangle,
  AlertCircle,
  RefreshCw
} from 'lucide-react';
import { fetchApiHealth } from '@/api/auth';
import { PerformanceAnalyticsView } from '@/components/analytics/PerformanceAnalyticsView';
import { AuthModal } from '@/components/auth/AuthModal';
import { DocumentHubView } from '@/components/documents/DocumentHubView';
import { SemanticSearchPanel } from '@/components/documents/SemanticSearchPanel';
import { FlashcardsWorkspaceView } from '@/components/flashcards/FlashcardsWorkspaceView';
import { NotesWorkspaceView } from '@/components/notes/NotesWorkspaceView';
import { PlannerWorkspaceView } from '@/components/planner/PlannerWorkspaceView';
import { QuizzesWorkspaceView } from '@/components/quizzes/QuizzesWorkspaceView';
import { TutorWorkspaceView } from '@/components/tutor/TutorWorkspaceView';
import { useAnalyticsData } from '@/hooks/useAnalytics';
import { useAuthSession } from '@/hooks/useAuth';
import { useDocuments } from '@/hooks/useDocuments';
import { useSemanticSearch } from '@/hooks/useSemanticSearch';
import { formatAccuracyDelta, formatPercent } from '@/utils/analytics';

interface NavItem {
  id: string;
  name: string;
  icon: React.ElementType;
  badge?: string;
  description: string;
}

const NAV_ITEMS: NavItem[] = [
  { id: 'dashboard', name: 'Dashboard', icon: LayoutDashboard, description: 'Overview and study progress' },
  { id: 'tutor', name: 'AI Study Tutor', icon: Bot, badge: 'Socratic', description: 'Conversational tutor with memory' },
  { id: 'documents', name: 'Document Hub & RAG', icon: Files, badge: 'Multimodal', description: 'Query slides, PDFs & notes' },
  { id: 'notes', name: 'Notes & Summaries', icon: BookOpen, description: 'AI Cornell notes & cheat sheets' },
  { id: 'quizzes', name: 'Quizzes & Mock Tests', icon: HelpCircle, badge: 'Adaptive', description: 'Practice exams with rationale' },
  { id: 'flashcards', name: 'Flashcard Decks', icon: Layers, description: 'Spaced repetition (SM-2) decks' },
  { id: 'planner', name: 'Smart Study Planner', icon: Calendar, description: 'Exam timetables & revision queue' },
  { id: 'analytics', name: 'Performance Analytics', icon: BarChart3, description: 'Mastery scores and weak areas' },
];

export default function App() {
  const [activeTab, setActiveTab] = useState<string>('dashboard');
  const [mobileMenuOpen, setMobileMenuOpen] = useState<boolean>(false);
  const [apiHealth, setApiHealth] = useState<{ status: string; version?: string } | null>(null);
  const [authModalOpen, setAuthModalOpen] = useState<boolean>(false);
  const [authModalMode, setAuthModalMode] = useState<'login' | 'register'>('login');
  const [globalSearchOpen, setGlobalSearchOpen] = useState<boolean>(false);

  const {
    user,
    isAuthenticated,
    isRestoring,
    isSubmitting,
    authError,
    sessionNotice,
    login,
    registerAndLogin,
    logout,
    clearAuthError,
    clearSessionNotice,
  } = useAuthSession();

  const analytics = useAnalyticsData({
    isAuthenticated,
    isRestoring,
    initialWindowDays: 30,
  });

  const docsState = useDocuments({
    isAuthenticated,
    isRestoring,
    onDocumentsChanged: analytics.refresh,
  });

  const searchState = useSemanticSearch({
    isAuthenticated,
    initialTopK: 8,
  });

  useEffect(() => {
    if (!isAuthenticated) {
      setGlobalSearchOpen(false);
    }
  }, [isAuthenticated]);

  const handleGlobalSearchSubmit = (event: React.FormEvent) => {
    event.preventDefault();
    if (!isAuthenticated) {
      openAuthModal('login');
      return;
    }
    if (!searchState.query.trim()) {
      return;
    }
    if (activeTab !== 'documents') {
      setGlobalSearchOpen(true);
    }
    void searchState.executeSearch();
  };

  // Poll local API health check via typed client using VITE_API_BASE_URL
  useEffect(() => {
    const controller = new AbortController();
    fetchApiHealth(controller.signal)
      .then((data) => setApiHealth({ status: data.status, version: data.version }))
      .catch(() => setApiHealth({ status: 'standby' }));
    return () => controller.abort();
  }, []);

  const getInitials = (fullName: string): string => {
    const parts = fullName.trim().split(/\s+/).filter(Boolean);
    if (parts.length === 0) return 'LM';
    if (parts.length === 1) return parts[0].slice(0, 2).toUpperCase();
    return `${parts[0][0]}${parts[parts.length - 1][0]}`.toUpperCase();
  };

  const openAuthModal = (mode: 'login' | 'register' = 'login') => {
    setAuthModalMode(mode);
    setAuthModalOpen(true);
  };

  const activeItem = NAV_ITEMS.find((item) => item.id === activeTab) || NAV_ITEMS[0];

  return (
    <div className="flex h-screen bg-slate-50 text-slate-800 font-sans overflow-hidden">
      {/* Mobile Backdrop */}
      {mobileMenuOpen && (
        <div
          className="fixed inset-0 z-40 bg-slate-900/40 backdrop-blur-sm lg:hidden"
          onClick={() => setMobileMenuOpen(false)}
        />
      )}

      {/* Sidebar Navigation */}
      <aside
        className={`fixed inset-y-0 left-0 z-50 w-72 bg-white border-r border-slate-200 flex flex-col transition-transform duration-200 ease-in-out lg:static lg:translate-x-0 ${
          mobileMenuOpen ? 'translate-x-0' : '-translate-x-full'
        }`}
      >
        {/* Brand Header */}
        <div className="p-6 border-b border-slate-100 flex items-center justify-between">
          <div className="flex items-center gap-3">
            <div className="h-10 w-10 rounded-xl bg-gradient-to-tr from-brand-600 to-indigo-500 flex items-center justify-center text-white shadow-md shadow-brand-500/20">
              <Brain className="h-6 w-6" />
            </div>
            <div>
              <div className="flex items-center gap-2">
                <span className="font-bold text-lg tracking-tight text-slate-900">LearnMate</span>
                <span className="text-xs font-semibold px-1.5 py-0.5 rounded bg-brand-50 text-brand-600 border border-brand-200">
                  AI
                </span>
              </div>
              <p className="text-xs text-slate-400">Personalized Learning OS</p>
            </div>
          </div>
          <button
            type="button"
            onClick={() => setMobileMenuOpen(false)}
            aria-label="Close navigation menu"
            className="lg:hidden text-slate-400 hover:text-slate-600"
          >
            <X className="h-5 w-5" />
          </button>
        </div>

        {/* Navigation Links */}
        <nav className="flex-1 overflow-y-auto px-4 py-4 space-y-1">
          <div className="px-3 pb-2 text-[11px] font-semibold tracking-wider text-slate-400 uppercase">
            Core Modules
          </div>
          {NAV_ITEMS.map((item) => {
            const Icon = item.icon;
            const isActive = activeTab === item.id;
            return (
              <button
                key={item.id}
                onClick={() => {
                  setActiveTab(item.id);
                  setMobileMenuOpen(false);
                }}
                className={`w-full flex items-center justify-between px-3.5 py-2.5 rounded-xl text-sm font-medium transition-all duration-150 ${
                  isActive
                    ? 'bg-brand-50 text-brand-700 shadow-sm font-semibold'
                    : 'text-slate-600 hover:bg-slate-100/70 hover:text-slate-900'
                }`}
              >
                <div className="flex items-center gap-3">
                  <Icon
                    className={`h-4.5 w-4.5 ${
                      isActive ? 'text-brand-600' : 'text-slate-400 group-hover:text-slate-600'
                    }`}
                  />
                  <span>{item.name}</span>
                </div>
                {item.badge && (
                  <span
                    className={`text-[10px] px-2 py-0.5 rounded-full font-medium ${
                      isActive
                        ? 'bg-brand-200/60 text-brand-800'
                        : 'bg-slate-100 text-slate-600'
                    }`}
                  >
                    {item.badge}
                  </span>
                )}
              </button>
            );
          })}
        </nav>

        {/* User Card & Session Controls */}
        <div className="p-4 border-t border-slate-100 bg-slate-50/50">
          {isRestoring ? (
            <div className="flex items-center gap-3 p-2.5 rounded-xl bg-white border border-slate-200/80">
              <div className="h-9 w-9 rounded-full bg-slate-100 flex items-center justify-center text-slate-400">
                <Loader2 className="h-4 w-4 animate-spin" />
              </div>
              <div className="text-left">
                <p className="text-xs font-semibold text-slate-700">Restoring session...</p>
                <p className="text-[11px] text-slate-400">Checking credentials</p>
              </div>
            </div>
          ) : isAuthenticated && user ? (
            <div className="flex items-center justify-between p-2 rounded-xl bg-white border border-slate-200/80">
              <div className="flex items-center gap-3 min-w-0">
                <div className="h-9 w-9 shrink-0 rounded-full bg-gradient-to-br from-indigo-400 to-purple-500 text-white font-semibold text-sm flex items-center justify-center shadow-sm">
                  {getInitials(user.name)}
                </div>
                <div className="text-left min-w-0">
                  <p className="text-xs font-semibold text-slate-800 truncate">{user.name}</p>
                  <p className="text-[11px] text-slate-400 truncate">{user.email}</p>
                </div>
              </div>
              <button
                type="button"
                onClick={() => void logout()}
                disabled={isSubmitting}
                title="Sign out"
                aria-label="Sign out"
                className="p-1.5 rounded-lg text-slate-400 hover:text-rose-600 hover:bg-rose-50 transition-colors disabled:opacity-50"
              >
                <LogOut className="h-4 w-4" />
              </button>
            </div>
          ) : (
            <div className="p-3 rounded-xl bg-white border border-slate-200/80 space-y-2.5">
              <div className="flex items-center gap-2.5">
                <div className="h-8 w-8 rounded-full bg-slate-100 text-slate-500 font-semibold text-xs flex items-center justify-center">
                  LM
                </div>
                <div className="text-left">
                  <p className="text-xs font-semibold text-slate-800">Not signed in</p>
                  <p className="text-[11px] text-slate-400">Sign in to load personal data</p>
                </div>
              </div>
              <button
                type="button"
                onClick={() => openAuthModal('login')}
                className="w-full py-2 px-3 rounded-lg bg-brand-600 hover:bg-brand-700 text-white text-xs font-semibold flex items-center justify-center gap-1.5 transition-colors shadow-sm"
              >
                <LogIn className="h-3.5 w-3.5" />
                <span>Sign In</span>
              </button>
            </div>
          )}
        </div>
      </aside>

      {/* Main Content Area */}
      <div className="flex-1 flex flex-col min-w-0 overflow-hidden">
        {/* Top Navbar */}
        <header className="h-16 bg-white border-b border-slate-200 px-6 flex items-center justify-between gap-4">
          <div className="flex items-center gap-4">
            <button
              type="button"
              onClick={() => setMobileMenuOpen(true)}
              aria-label="Open navigation menu"
              className="lg:hidden text-slate-600 hover:text-slate-900"
            >
              <Menu className="h-6 w-6" />
            </button>
            <div>
              <h1 className="text-lg font-bold text-slate-900 tracking-tight flex items-center gap-2">
                {activeItem.name}
              </h1>
              <p className="text-xs text-slate-400 hidden sm:block">
                {activeItem.description}
              </p>
            </div>
          </div>

          {/* Quick Actions & Status */}
          <div className="flex items-center gap-3">
            {/* Global Semantic Search Bar */}
            <form onSubmit={handleGlobalSearchSubmit} className="relative hidden md:block">
              <Search className="absolute left-3 top-2.5 h-4 w-4 text-slate-400 pointer-events-none" />
              <input
                type="text"
                value={searchState.query}
                onChange={(e) => searchState.setQuery(e.target.value)}
                placeholder="Search lectures, notes, concepts..."
                aria-label="Global semantic search"
                className="pl-9 pr-14 py-1.5 text-xs rounded-lg border border-slate-200 bg-slate-50 focus:bg-white focus:outline-none focus:ring-2 focus:ring-brand-500/20 focus:border-brand-500 transition-all w-64"
              />
              {searchState.query && (
                <button
                  type="submit"
                  aria-label="Run semantic search"
                  className="absolute right-1.5 top-1 px-2 py-0.5 rounded bg-brand-600 hover:bg-brand-700 text-white text-[10px] font-semibold transition-colors"
                >
                  Go
                </button>
              )}
            </form>

            {/* Backend Connectivity Status Pill */}
            <div className="flex items-center gap-1.5 px-3 py-1.5 rounded-full border border-slate-200 bg-slate-50 text-xs">
              <span
                className={`h-2 w-2 rounded-full ${
                  apiHealth?.status === 'ok'
                    ? 'bg-emerald-500 ring-2 ring-emerald-200'
                    : 'bg-amber-400 ring-2 ring-amber-100'
                }`}
              />
              <span className="text-[11px] font-medium text-slate-600 hidden sm:inline">
                {apiHealth?.status === 'ok'
                  ? `API Online (${apiHealth.version || 'v0.1.0'})`
                  : 'FastAPI Standby'}
              </span>
            </div>

            <button
              type="button"
              onClick={() => setActiveTab('planner')}
              aria-label="Open study schedule and recommendations"
              title="Open study schedule and recommendations"
              className="p-2 rounded-lg text-slate-400 hover:text-slate-600 hover:bg-slate-100 transition-colors relative"
            >
              <Bell className="h-4.5 w-4.5" />
              {isAuthenticated &&
                ((analytics.overview?.flashcard_sm2_summary.due_now ?? 0) > 0 ||
                  (analytics.overview?.planner_summary.missed_items_count ?? 0) > 0) && (
                  <span className="absolute top-1.5 right-1.5 h-2 w-2 bg-brand-500 rounded-full" />
                )}
            </button>

            {!isRestoring && !isAuthenticated && (
              <button
                type="button"
                onClick={() => openAuthModal('login')}
                className="hidden sm:inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg bg-brand-600 hover:bg-brand-700 text-white text-xs font-semibold transition-colors shadow-sm"
              >
                <LogIn className="h-3.5 w-3.5" />
                <span>Sign In</span>
              </button>
            )}
          </div>
        </header>

        {/* Scrollable View Container */}
        <main className="flex-1 overflow-y-auto p-6 md:p-8 space-y-6">
          {sessionNotice && (
            <div
              role="status"
              className="flex items-center justify-between gap-4 p-4 rounded-2xl bg-amber-50 border border-amber-200 text-amber-800 text-xs"
            >
              <div className="flex items-center gap-2.5">
                <AlertTriangle className="h-4 w-4 shrink-0 text-amber-600" />
                <span>{sessionNotice}</span>
              </div>
              <div className="flex items-center gap-2 shrink-0">
                {!isAuthenticated && (
                  <button
                    type="button"
                    onClick={() => openAuthModal('login')}
                    className="px-3 py-1.5 rounded-lg bg-amber-600 hover:bg-amber-700 text-white font-semibold transition-colors"
                  >
                    Sign In
                  </button>
                )}
                <button
                  type="button"
                  onClick={clearSessionNotice}
                  aria-label="Dismiss session notice"
                  className="p-1 rounded-md text-amber-600 hover:bg-amber-100"
                >
                  <X className="h-4 w-4" />
                </button>
              </div>
            </div>
          )}
          {globalSearchOpen && activeTab !== 'documents' && isAuthenticated && (
            <SemanticSearchPanel
              documents={docsState.documents}
              search={searchState}
              title="Global Semantic Search"
              onClose={() => setGlobalSearchOpen(false)}
              onOpenDocumentHub={() => {
                setGlobalSearchOpen(false);
                setActiveTab('documents');
              }}
            />
          )}
          {activeTab === 'tutor' ? (
            <TutorWorkspaceView
              isAuthenticated={isAuthenticated}
              isRestoring={isRestoring}
              documents={docsState.documents}
              onRequestSignIn={() => openAuthModal('login')}
              onTutorActivity={analytics.refresh}
            />
          ) : activeTab === 'documents' ? (
            <DocumentHubView
              isAuthenticated={isAuthenticated}
              isRestoring={isRestoring}
              docsState={docsState}
              searchState={searchState}
              onRequestSignIn={() => openAuthModal('login')}
            />
          ) : activeTab === 'notes' ? (
            <NotesWorkspaceView
              isAuthenticated={isAuthenticated}
              isRestoring={isRestoring}
              documents={docsState.documents}
              onRequestSignIn={() => openAuthModal('login')}
              onNotesChanged={analytics.refresh}
            />
          ) : activeTab === 'quizzes' ? (
            <QuizzesWorkspaceView
              isAuthenticated={isAuthenticated}
              isRestoring={isRestoring}
              documents={docsState.documents}
              onRequestSignIn={() => openAuthModal('login')}
              onQuizActivity={analytics.refresh}
            />
          ) : activeTab === 'flashcards' ? (
            <FlashcardsWorkspaceView
              isAuthenticated={isAuthenticated}
              isRestoring={isRestoring}
              documents={docsState.documents}
              onRequestSignIn={() => openAuthModal('login')}
              onFlashcardActivity={analytics.refresh}
            />
          ) : activeTab === 'planner' ? (
            <PlannerWorkspaceView
              isAuthenticated={isAuthenticated}
              isRestoring={isRestoring}
              documents={docsState.documents}
              analyticsOverview={analytics.overview}
              onRequestSignIn={() => openAuthModal('login')}
              onOpenTab={(tab) => setActiveTab(tab)}
              onPlannerActivity={analytics.refresh}
            />
          ) : activeTab === 'analytics' ? (
            <PerformanceAnalyticsView
              isAuthenticated={isAuthenticated}
              isRestoring={isRestoring}
              analytics={analytics}
              onRequestSignIn={() => openAuthModal('login')}
            />
          ) : (
            <>
              {/* Welcome Banner */}
              <div className="relative overflow-hidden rounded-2xl bg-gradient-to-r from-brand-600 via-indigo-600 to-indigo-800 p-6 md:p-8 text-white shadow-lg shadow-brand-500/10">
                <div className="relative z-10 max-w-2xl">
                  <div className="inline-flex items-center gap-2 px-3 py-1 rounded-full bg-white/10 backdrop-blur-md text-xs font-medium text-brand-100 mb-3 border border-white/10">
                    <Sparkles className="h-3.5 w-3.5 text-amber-300" />
                    Adaptive Learning Initialized
                  </div>
                  <h2 className="text-2xl md:text-3xl font-extrabold tracking-tight">
                    Welcome to LearnMate AI
                  </h2>
                  <p className="mt-2 text-sm text-brand-100 leading-relaxed">
                    Your intelligent study companion. Connect your lecture slides, ask Socratic questions, generate custom quizzes, and master complex concepts with spaced repetition.
                  </p>
                  <div className="mt-5 flex flex-wrap gap-3">
                    <button
                      onClick={() => setActiveTab('tutor')}
                      className="px-4 py-2 bg-white text-brand-700 hover:bg-brand-50 rounded-xl text-xs font-bold transition-all shadow-sm flex items-center gap-2"
                    >
                      <Bot className="h-4 w-4" />
                      Start AI Tutor Session
                    </button>
                    <button
                      onClick={() => setActiveTab('documents')}
                      className="px-4 py-2 bg-brand-500/30 hover:bg-brand-500/40 border border-white/20 text-white rounded-xl text-xs font-semibold transition-all flex items-center gap-2"
                    >
                      <Files className="h-4 w-4" />
                      Upload Course Materials
                    </button>
                    <button
                      onClick={() => setActiveTab('analytics')}
                      className="px-4 py-2 bg-brand-500/30 hover:bg-brand-500/40 border border-white/20 text-white rounded-xl text-xs font-semibold transition-all flex items-center gap-2"
                    >
                      <BarChart3 className="h-4 w-4" />
                      View Performance Analytics
                    </button>
                  </div>
                </div>

                {/* Decorative background circle */}
                <div className="absolute -right-12 -bottom-12 w-64 h-64 rounded-full bg-white/5 pointer-events-none" />
              </div>

              {/* Live Metric Summary Cards */}
              {isRestoring || (isAuthenticated && analytics.isLoading && !analytics.overview) ? (
                <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-4" aria-busy="true">
                  {[0, 1, 2, 3].map((idx) => (
                    <div
                      key={idx}
                      className="bg-white p-5 rounded-2xl border border-slate-200/80 shadow-sm h-28 animate-pulse space-y-2.5"
                    >
                      <div className="h-3 w-24 rounded bg-slate-200" />
                      <div className="h-6 w-20 rounded bg-slate-200" />
                      <div className="h-3 w-28 rounded bg-slate-100" />
                    </div>
                  ))}
                </div>
              ) : !isAuthenticated ? (
                <div className="bg-white p-5 rounded-2xl border border-slate-200/80 shadow-sm flex flex-wrap items-center justify-between gap-4">
                  <div className="flex items-center gap-3">
                    <div className="h-10 w-10 rounded-xl bg-brand-50 text-brand-600 flex items-center justify-center shrink-0">
                      <BarChart3 className="h-5 w-5" />
                    </div>
                    <div>
                      <p className="text-xs font-bold text-slate-800">
                        Sign in to load live study metrics
                      </p>
                      <p className="text-xs text-slate-500 mt-0.5">
                        View your real study streak, quiz accuracy, SM-2 due cards, and indexed course documents.
                      </p>
                    </div>
                  </div>
                  <button
                    type="button"
                    onClick={() => openAuthModal('login')}
                    className="px-4 py-2 rounded-xl bg-brand-600 hover:bg-brand-700 text-white text-xs font-semibold flex items-center gap-1.5 transition-colors shadow-sm"
                  >
                    <LogIn className="h-3.5 w-3.5" />
                    <span>Sign In</span>
                  </button>
                </div>
              ) : analytics.error ? (
                <div
                  role="alert"
                  className="bg-rose-50 border border-rose-200 rounded-2xl p-4 flex flex-wrap items-center justify-between gap-3 text-rose-800 text-xs"
                >
                  <div className="flex items-center gap-2.5">
                    <AlertCircle className="h-4 w-4 text-rose-600 shrink-0" />
                    <span>Failed to load live dashboard metrics: {analytics.error}</span>
                  </div>
                  <button
                    type="button"
                    onClick={analytics.refresh}
                    className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg bg-rose-600 hover:bg-rose-700 text-white font-semibold transition-colors"
                  >
                    <RefreshCw className="h-3.5 w-3.5" />
                    <span>Retry</span>
                  </button>
                </div>
              ) : analytics.overview ? (
                <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-4">
                  <div className="bg-white p-5 rounded-2xl border border-slate-200/80 shadow-sm flex items-center justify-between">
                    <div>
                      <p className="text-xs font-medium text-slate-400">Current Study Streak</p>
                      <p className="text-2xl font-bold text-slate-800 mt-1">
                        {analytics.overview.engagement_summary.current_streak_days}{' '}
                        {analytics.overview.engagement_summary.current_streak_days === 1 ? 'Day' : 'Days'}
                      </p>
                      <span className="text-[11px] text-amber-600 font-medium flex items-center gap-1 mt-1">
                        <Flame className="h-3 w-3 fill-amber-500" />
                        Best: {analytics.overview.engagement_summary.longest_streak_days}d ({analytics.overview.engagement_summary.active_days_in_window} active)
                      </span>
                    </div>
                    <div className="h-12 w-12 rounded-xl bg-amber-50 text-amber-500 flex items-center justify-center">
                      <Flame className="h-6 w-6" />
                    </div>
                  </div>

                  <div className="bg-white p-5 rounded-2xl border border-slate-200/80 shadow-sm flex items-center justify-between">
                    <div>
                      <p className="text-xs font-medium text-slate-400">Quiz Accuracy</p>
                      <p className="text-2xl font-bold text-slate-800 mt-1">
                        {formatPercent(analytics.overview.quiz_summary.overall_accuracy, 1)}
                      </p>
                      <span
                        className={`text-[11px] font-medium flex items-center gap-1 mt-1 ${
                          formatAccuracyDelta(analytics.overview.quiz_summary.accuracy_delta).tone === 'positive'
                            ? 'text-emerald-600'
                            : formatAccuracyDelta(analytics.overview.quiz_summary.accuracy_delta).tone === 'negative'
                              ? 'text-rose-600'
                              : 'text-slate-400'
                        }`}
                      >
                        {formatAccuracyDelta(analytics.overview.quiz_summary.accuracy_delta).label}
                      </span>
                    </div>
                    <div className="h-12 w-12 rounded-xl bg-emerald-50 text-emerald-600 flex items-center justify-center">
                      <Activity className="h-6 w-6" />
                    </div>
                  </div>

                  <div className="bg-white p-5 rounded-2xl border border-slate-200/80 shadow-sm flex items-center justify-between">
                    <div>
                      <p className="text-xs font-medium text-slate-400">SRS Cards Due</p>
                      <p className="text-2xl font-bold text-slate-800 mt-1">
                        {analytics.overview.flashcard_sm2_summary.due_now} Cards
                      </p>
                      <span className="text-[11px] text-indigo-600 font-medium flex items-center gap-1 mt-1">
                        <Clock className="h-3 w-3" />
                        {analytics.overview.flashcard_sm2_summary.overdue_now} overdue •{' '}
                        {analytics.overview.flashcard_sm2_summary.known_cards}/
                        {analytics.overview.flashcard_sm2_summary.total_cards} known
                      </span>
                    </div>
                    <div className="h-12 w-12 rounded-xl bg-indigo-50 text-indigo-600 flex items-center justify-center">
                      <Layers className="h-6 w-6" />
                    </div>
                  </div>

                  <div className="bg-white p-5 rounded-2xl border border-slate-200/80 shadow-sm flex items-center justify-between">
                    <div>
                      <p className="text-xs font-medium text-slate-400">Indexed Course Docs</p>
                      <p className="text-2xl font-bold text-slate-800 mt-1">
                        {analytics.overview.engagement_summary.documents_indexed_count}{' '}
                        {analytics.overview.engagement_summary.documents_indexed_count === 1 ? 'File' : 'Files'}
                      </p>
                      <span className="text-[11px] text-slate-400 font-medium flex items-center gap-1 mt-1">
                        {analytics.overview.engagement_summary.notes_count} notes •{' '}
                        {analytics.overview.engagement_summary.tutor_sessions_count} tutor sessions
                      </span>
                    </div>
                    <div className="h-12 w-12 rounded-xl bg-brand-50 text-brand-600 flex items-center justify-center">
                      <Files className="h-6 w-6" />
                    </div>
                  </div>
                </div>
              ) : null}

              {/* Quick Launch Grid */}
              <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
                <div className="bg-white p-6 rounded-2xl border border-slate-200/80 shadow-sm">
                  <div className="flex items-center justify-between mb-4">
                    <div className="flex items-center gap-2">
                      <div className="h-8 w-8 rounded-lg bg-indigo-50 text-indigo-600 flex items-center justify-center">
                        <Bot className="h-4 w-4" />
                      </div>
                      <h3 className="font-bold text-sm text-slate-800">AI Socratic Tutor</h3>
                    </div>
                    <span className="text-[10px] px-2 py-0.5 rounded-full bg-slate-100 text-slate-500 font-medium">
                      Active Provider Ready
                    </span>
                  </div>
                  <p className="text-xs text-slate-500 leading-relaxed mb-4">
                    Ask challenging conceptual questions from your study materials. The AI Tutor prompts you with guided reasoning instead of just giving away the final answers.
                  </p>
                  <button
                    onClick={() => setActiveTab('tutor')}
                    className="w-full py-2.5 rounded-xl border border-slate-200 hover:border-brand-500 hover:text-brand-600 text-xs font-bold text-slate-700 flex items-center justify-center gap-2 transition-all"
                  >
                    Launch Tutor Workspace
                    <ArrowRight className="h-3.5 w-3.5" />
                  </button>
                </div>

                <div className="bg-white p-6 rounded-2xl border border-slate-200/80 shadow-sm">
                  <div className="flex items-center justify-between mb-4">
                    <div className="flex items-center gap-2">
                      <div className="h-8 w-8 rounded-lg bg-emerald-50 text-emerald-600 flex items-center justify-center">
                        <HelpCircle className="h-4 w-4" />
                      </div>
                      <h3 className="font-bold text-sm text-slate-800">Adaptive Mock Tests</h3>
                    </div>
                    <span className="text-[10px] px-2 py-0.5 rounded-full bg-emerald-50 text-emerald-600 font-medium">
                      Weak Spot Detection
                    </span>
                  </div>
                  <p className="text-xs text-slate-500 leading-relaxed mb-4">
                    Generate practice exams from your documents. Questions adapt based on previous quiz attempts to reinforce areas where your confidence score is lowest.
                  </p>
                  <button
                    onClick={() => setActiveTab('quizzes')}
                    className="w-full py-2.5 rounded-xl border border-slate-200 hover:border-emerald-500 hover:text-emerald-600 text-xs font-bold text-slate-700 flex items-center justify-center gap-2 transition-all"
                  >
                    Create Practice Exam
                    <ArrowRight className="h-3.5 w-3.5" />
                  </button>
                </div>
              </div>

              {/* Priority Topics & SM-2 Queue Summary */}
              <div className="bg-white rounded-2xl border border-slate-200/80 shadow-sm p-6">
                <div className="flex items-center justify-between mb-4">
                  <h3 className="font-bold text-sm text-slate-800 flex items-center gap-2">
                    <Calendar className="h-4 w-4 text-brand-600" />
                    Topic Priority &amp; SM-2 Review Summary
                  </h3>
                  <button
                    onClick={() => setActiveTab('analytics')}
                    className="text-xs text-brand-600 font-semibold hover:text-brand-700 flex items-center gap-1"
                  >
                    Open Performance Analytics
                    <ChevronRight className="h-3.5 w-3.5" />
                  </button>
                </div>

                {!isAuthenticated ? (
                  <p className="text-xs text-slate-400">
                    Sign in to view your ranked study topics and upcoming SM-2 card reviews.
                  </p>
                ) : analytics.isLoading && !analytics.topics ? (
                  <div className="space-y-2.5 animate-pulse">
                    <div className="h-12 rounded-xl bg-slate-100" />
                    <div className="h-12 rounded-xl bg-slate-100" />
                  </div>
                ) : analytics.error ? (
                  <p className="text-xs text-rose-600">{analytics.error}</p>
                ) : analytics.topics && analytics.topics.topics.length > 0 ? (
                  <div className="space-y-3">
                    {analytics.topics.topics.slice(0, 3).map((topic) => (
                      <div
                        key={topic.topic}
                        className="flex items-center justify-between p-3.5 rounded-xl bg-slate-50 border border-slate-100"
                      >
                        <div className="flex items-center gap-3 min-w-0">
                          <div
                            className={`h-2 w-2 rounded-full shrink-0 ${
                              topic.mastery_level === 'weak'
                                ? 'bg-rose-500'
                                : topic.mastery_level === 'moderate'
                                  ? 'bg-amber-500'
                                  : 'bg-emerald-500'
                            }`}
                          />
                          <div className="min-w-0">
                            <p className="text-xs font-bold text-slate-800 truncate">{topic.topic}</p>
                            <p className="text-[11px] text-slate-400">
                              Mastery {topic.mastery_percentage.toFixed(0)}% • {topic.due_cards} cards due
                            </p>
                          </div>
                        </div>
                        <span
                          className={`text-xs font-semibold px-2.5 py-1 rounded-lg border capitalize ${
                            topic.mastery_level === 'weak'
                              ? 'bg-rose-50 text-rose-700 border-rose-200'
                              : topic.mastery_level === 'moderate'
                                ? 'bg-amber-50 text-amber-700 border-amber-200'
                                : 'bg-emerald-50 text-emerald-700 border-emerald-200'
                          }`}
                        >
                          {topic.mastery_level}
                        </span>
                      </div>
                    ))}
                  </div>
                ) : (
                  <p className="text-xs text-slate-400">
                    No weak topics or scheduled SM-2 flashcard reviews recorded yet.
                  </p>
                )}
              </div>
            </>
          )}
        </main>
      </div>

      <AuthModal
        isOpen={authModalOpen}
        initialMode={authModalMode}
        isSubmitting={isSubmitting}
        serverError={authError}
        onClose={() => setAuthModalOpen(false)}
        onClearError={clearAuthError}
        onLogin={login}
        onRegister={registerAndLogin}
      />
    </div>
  );
}
