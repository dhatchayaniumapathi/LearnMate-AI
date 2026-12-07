import React, { useMemo, useState } from 'react';
import {
  AlertCircle,
  Archive,
  Calendar,
  Check,
  Globe,
  GraduationCap,
  Loader2,
  Plus,
  RefreshCw,
  RotateCcw,
  Sparkles,
  Square,
  Trash2,
  X,
} from 'lucide-react';
import { StudyTaskCard } from '@/components/planner/StudyTaskCard';
import type { UseStudyPlannerResult } from '@/hooks/useStudyPlanner';
import type { DocumentResponse } from '@/types/documents';
import type { StudyScheduleDayResponse } from '@/types/planner';
import { resolveClientTimezone } from '@/utils/analytics';
import {
  LearnMateNavTab,
  MAX_PLANNER_TITLE_CHARS,
  addDaysToIsoDate,
  classifyScheduleDay,
  formatCalendarDate,
  getLocalTodayIsoDate,
} from '@/utils/planner';

interface StudyPlanViewProps {
  planner: UseStudyPlannerResult;
  documents: DocumentResponse[];
  defaultDailyMinutes: number;
  onOpenTab?: (tab: LearnMateNavTab) => void;
}

export function StudyPlanView({
  planner,
  documents,
  defaultDailyMinutes,
  onOpenTab,
}: StudyPlanViewProps) {
  const todayIso = useMemo(() => getLocalTodayIsoDate(), []);
  const timezoneName = useMemo(() => resolveClientTimezone(), []);

  // Exam form state
  const [showExamForm, setShowExamForm] = useState<boolean>(false);
  const [examTitle, setExamTitle] = useState<string>('');
  const [examSubject, setExamSubject] = useState<string>('');
  const [examDate, setExamDate] = useState<string>(() => addDaysToIsoDate(todayIso, 14));
  const [examPriority, setExamPriority] = useState<number>(4);
  const [examTopics, setExamTopics] = useState<string>('');
  const [examDocIds, setExamDocIds] = useState<string[]>([]);
  const [confirmDeleteExamId, setConfirmDeleteExamId] = useState<string | null>(null);

  // Schedule generator form state
  const [showGenForm, setShowGenForm] = useState<boolean>(false);
  const [schedTitle, setSchedTitle] = useState<string>('');
  const [startDate, setStartDate] = useState<string>(todayIso);
  const [endDate, setEndDate] = useState<string>(() => addDaysToIsoDate(todayIso, 6));
  const [dailyMinutes, setDailyMinutes] = useState<number>(defaultDailyMinutes);
  const [selectedExamIds, setSelectedExamIds] = useState<string[]>([]);
  const [confirmDeleteSchedId, setConfirmDeleteSchedId] = useState<string | null>(null);

  const activeExams = useMemo(
    () => planner.exams.filter((e) => !e.is_archived),
    [planner.exams],
  );

  const toggleExamDoc = (docId: string) => {
    setExamDocIds((prev) =>
      prev.includes(docId) ? prev.filter((id) => id !== docId) : [...prev, docId],
    );
  };

  const toggleScheduleExam = (examId: string) => {
    setSelectedExamIds((prev) =>
      prev.includes(examId) ? prev.filter((id) => id !== examId) : [...prev, examId],
    );
  };

  const handleExamSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    const created = await planner.createExam({
      title: examTitle,
      subject: examSubject,
      examDate,
      priorityWeight: examPriority,
      documentIds: examDocIds,
      topicsText: examTopics,
    });
    if (created) {
      setExamTitle('');
      setExamSubject('');
      setExamTopics('');
      setExamDocIds([]);
      setShowExamForm(false);
    }
  };

  const handleScheduleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    const created = await planner.generateSchedule({
      title: schedTitle,
      startDate,
      endDate,
      dailyMinutesDefault: dailyMinutes,
      timezoneName,
      examIds: selectedExamIds.length > 0 ? selectedExamIds : null,
      replaceActive: true,
    });
    if (created) {
      setSchedTitle('');
      setShowGenForm(false);
    }
  };

  const schedule = planner.currentSchedule;

  const groupedDays = useMemo(() => {
    const groups: {
      overdue: StudyScheduleDayResponse[];
      today: StudyScheduleDayResponse[];
      upcoming: StudyScheduleDayResponse[];
      completedPast: StudyScheduleDayResponse[];
    } = {
      overdue: [],
      today: [],
      upcoming: [],
      completedPast: [],
    };
    if (!schedule) return groups;
    for (const day of schedule.days) {
      const bucket = classifyScheduleDay(day, todayIso);
      if (bucket === 'overdue') groups.overdue.push(day);
      else if (bucket === 'today') groups.today.push(day);
      else if (bucket === 'upcoming') groups.upcoming.push(day);
      else groups.completedPast.push(day);
    }
    return groups;
  }, [schedule, todayIso]);

  return (
    <div className="space-y-6">
      {/* Exam Targets Management */}
      <div className="bg-white rounded-2xl border border-slate-200/80 shadow-sm p-5 space-y-4">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div>
            <h3 className="text-sm font-bold text-slate-900 flex items-center gap-2">
              <GraduationCap className="h-4 w-4 text-brand-600" />
              Exam Targets &amp; Deadlines ({planner.exams.length})
            </h3>
            <p className="text-[11px] text-slate-400">
              Prioritize high-weight upcoming exams and linked course documents when scheduling
            </p>
          </div>

          <div className="flex items-center gap-2">
            <label className="inline-flex items-center gap-1.5 text-[11px] text-slate-600 cursor-pointer">
              <input
                type="checkbox"
                checked={planner.includeArchivedExams}
                onChange={(e) => planner.setIncludeArchivedExams(e.target.checked)}
                className="rounded border-slate-300 text-brand-600"
              />
              <span>Show archived</span>
            </label>
            <button
              type="button"
              onClick={() => setShowExamForm((v) => !v)}
              className="inline-flex items-center gap-1 px-3 py-1.5 rounded-xl bg-brand-600 hover:bg-brand-700 text-white text-xs font-semibold transition-colors shadow-sm"
            >
              <Plus className="h-3.5 w-3.5" />
              <span>Add Exam</span>
            </button>
          </div>
        </div>

        {showExamForm && (
          <form
            onSubmit={(e) => void handleExamSubmit(e)}
            className="p-4 rounded-xl bg-slate-50 border border-slate-200 space-y-3"
          >
            <div className="grid grid-cols-1 md:grid-cols-4 gap-3">
              <input
                type="text"
                required
                maxLength={MAX_PLANNER_TITLE_CHARS}
                value={examTitle}
                onChange={(e) => setExamTitle(e.target.value)}
                placeholder="Exam title (e.g., Midterm 1)"
                aria-label="Exam title"
                className="text-xs rounded-xl border border-slate-200 bg-white px-3 py-2"
              />
              <input
                type="text"
                required
                maxLength={MAX_PLANNER_TITLE_CHARS}
                value={examSubject}
                onChange={(e) => setExamSubject(e.target.value)}
                placeholder="Subject (e.g., CS301)"
                aria-label="Exam subject"
                className="text-xs rounded-xl border border-slate-200 bg-white px-3 py-2"
              />
              <input
                type="date"
                required
                value={examDate}
                onChange={(e) => setExamDate(e.target.value)}
                aria-label="Exam date"
                className="text-xs rounded-xl border border-slate-200 bg-white px-3 py-2"
              />
              <select
                aria-label="Exam priority weight"
                value={examPriority}
                onChange={(e) => setExamPriority(Number(e.target.value))}
                className="text-xs rounded-xl border border-slate-200 bg-white px-3 py-2"
              >
                {[1, 2, 3, 4, 5].map((w) => (
                  <option key={w} value={w}>
                    Priority {w} / 5 {w === 5 ? '(Highest)' : w === 1 ? '(Lowest)' : ''}
                  </option>
                ))}
              </select>
            </div>

            <input
              type="text"
              value={examTopics}
              onChange={(e) => setExamTopics(e.target.value)}
              placeholder="Optional syllabus topics (comma-separated, e.g., Paxos, Raft, Clocks)"
              aria-label="Exam topics"
              className="w-full text-xs rounded-xl border border-slate-200 bg-white px-3 py-2"
            />

            {documents.length > 0 && (
              <div className="flex flex-wrap items-center gap-1.5">
                <span className="text-[11px] font-semibold text-slate-500">
                  Link documents:
                </span>
                {documents.map((doc) => {
                  const selected = examDocIds.includes(doc.id);
                  return (
                    <button
                      key={doc.id}
                      type="button"
                      onClick={() => toggleExamDoc(doc.id)}
                      className={`inline-flex items-center gap-1 px-2.5 py-1 rounded-full text-[11px] border max-w-[180px] ${
                        selected
                          ? 'bg-brand-600 text-white border-brand-600'
                          : 'bg-white text-slate-600 border-slate-200'
                      }`}
                    >
                      {selected && <Check className="h-3 w-3 shrink-0" />}
                      <span className="truncate">{doc.original_filename}</span>
                    </button>
                  );
                })}
              </div>
            )}

            <div className="flex justify-end gap-2">
              <button
                type="button"
                onClick={() => setShowExamForm(false)}
                className="px-3 py-1.5 rounded-lg border border-slate-200 bg-white text-xs font-semibold text-slate-600"
              >
                Cancel
              </button>
              <button
                type="submit"
                disabled={planner.isCreatingExam}
                className="px-3.5 py-1.5 rounded-lg bg-brand-600 hover:bg-brand-700 text-white text-xs font-semibold inline-flex items-center gap-1.5 disabled:opacity-50"
              >
                {planner.isCreatingExam && <Loader2 className="h-3.5 w-3.5 animate-spin" />}
                <span>Save Exam Target</span>
              </button>
            </div>
          </form>
        )}

        {planner.exams.length === 0 ? (
          <p className="text-xs text-slate-400">
            No exam targets added yet. Adding exams helps prioritize related documents and cutoff dates.
          </p>
        ) : (
          <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-3">
            {planner.exams.map((exam) => {
              const isBusy = Boolean(planner.busyExamIds[exam.id]);
              return (
                <div
                  key={exam.id}
                  className={`p-3.5 rounded-xl border space-y-1.5 ${
                    exam.is_archived
                      ? 'bg-slate-50 border-slate-200 opacity-75'
                      : 'bg-slate-50/70 border-slate-200/80'
                  }`}
                >
                  <div className="flex items-start justify-between gap-2">
                    <div className="min-w-0">
                      <p className="text-xs font-bold text-slate-900 truncate">{exam.title}</p>
                      <p className="text-[11px] text-slate-500 truncate">
                        {exam.subject} • {formatCalendarDate(exam.exam_date)}
                      </p>
                    </div>
                    <span className="text-[10px] font-bold px-2 py-0.5 rounded-full bg-indigo-50 text-indigo-700 border border-indigo-200 shrink-0">
                      P{exam.priority_weight}/5
                    </span>
                  </div>

                  {exam.topics.length > 0 && (
                    <p className="text-[10px] text-slate-400 truncate">
                      Topics: {exam.topics.join(', ')}
                    </p>
                  )}

                  <div className="flex items-center justify-end gap-1.5 pt-1">
                    <button
                      type="button"
                      disabled={isBusy}
                      onClick={() => void planner.toggleArchiveExam(exam)}
                      title={exam.is_archived ? 'Unarchive exam' : 'Archive exam'}
                      className="p-1 rounded text-slate-400 hover:text-brand-600"
                    >
                      <Archive className="h-3.5 w-3.5" />
                    </button>
                    {confirmDeleteExamId === exam.id ? (
                      <div className="flex items-center gap-1">
                        <button
                          type="button"
                          disabled={isBusy}
                          onClick={() =>
                            void planner.removeExam(exam.id).then((ok) => {
                              if (ok) setConfirmDeleteExamId(null);
                            })
                          }
                          className="px-2 py-0.5 rounded bg-rose-600 text-white text-[10px] font-semibold"
                        >
                          Confirm
                        </button>
                        <button
                          type="button"
                          onClick={() => setConfirmDeleteExamId(null)}
                          className="px-2 py-0.5 rounded border border-slate-200 bg-white text-[10px]"
                        >
                          Cancel
                        </button>
                      </div>
                    ) : (
                      <button
                        type="button"
                        disabled={isBusy}
                        onClick={() => setConfirmDeleteExamId(exam.id)}
                        aria-label={`Delete exam ${exam.title}`}
                        className="p-1 rounded text-slate-400 hover:text-rose-600"
                      >
                        <Trash2 className="h-3.5 w-3.5" />
                      </button>
                    )}
                  </div>
                </div>
              );
            })}
          </div>
        )}
      </div>

      {/* Action Error & Reschedule Summary Banners */}
      {planner.actionError && (
        <div
          role="alert"
          className="p-4 rounded-2xl bg-rose-50 border border-rose-200 flex items-center justify-between gap-3 text-xs text-rose-800"
        >
          <div className="flex items-center gap-2">
            <AlertCircle className="h-4 w-4 text-rose-600 shrink-0" />
            <span>{planner.actionError}</span>
          </div>
          <button
            type="button"
            onClick={planner.clearActionError}
            aria-label="Dismiss planner error"
            className="p-1 rounded hover:bg-rose-100 text-rose-600"
          >
            <X className="h-3.5 w-3.5" />
          </button>
        </div>
      )}

      {planner.lastRescheduleSummary && (
        <div
          role="status"
          className="p-4 rounded-2xl bg-indigo-50 border border-indigo-200 flex items-center justify-between gap-3 text-xs text-indigo-900"
        >
          <span>
            Rescheduled <strong>{planner.lastRescheduleSummary.rescheduled_count}</strong> missed
            tasks • Expired past exam:{' '}
            <strong>{planner.lastRescheduleSummary.expired_skipped_count}</strong> • Unscheduled
            overflow: <strong>{planner.lastRescheduleSummary.unscheduled_overflow_count}</strong>
          </span>
          <button
            type="button"
            onClick={planner.clearRescheduleSummary}
            aria-label="Dismiss reschedule summary"
            className="p-1 rounded hover:bg-indigo-100"
          >
            <X className="h-3.5 w-3.5" />
          </button>
        </div>
      )}

      {/* Generate Multi-Day Schedule Card */}
      <div className="bg-white rounded-2xl border border-slate-200/80 shadow-sm p-5 space-y-4">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div>
            <h3 className="text-sm font-bold text-slate-900 flex items-center gap-2">
              <Sparkles className="h-4 w-4 text-indigo-600" />
              Multi-Day Personalized Study Schedule
            </h3>
            <p className="text-[11px] text-slate-400">
              Combines weak topics, SM-2 overdue &amp; upcoming reviews, unfinished resources, and exam countdowns
            </p>
          </div>

          <div className="flex items-center gap-2">
            <button
              type="button"
              onClick={planner.refresh}
              disabled={planner.isLoading}
              className="inline-flex items-center gap-1 px-2.5 py-1.5 rounded-lg border border-slate-200 text-xs font-semibold text-slate-600"
            >
              <RefreshCw className={`h-3.5 w-3.5 ${planner.isLoading ? 'animate-spin' : ''}`} />
              <span>Refresh</span>
            </button>
            <button
              type="button"
              onClick={() => setShowGenForm((v) => !v)}
              className="inline-flex items-center gap-1.5 px-3.5 py-1.5 rounded-xl bg-indigo-600 hover:bg-indigo-700 text-white text-xs font-semibold shadow-sm"
            >
              <Calendar className="h-3.5 w-3.5" />
              <span>{showGenForm ? 'Hide Generator' : 'New Schedule'}</span>
            </button>
          </div>
        </div>

        {(showGenForm || (!schedule && !planner.isLoading)) && (
          <form
            onSubmit={(e) => void handleScheduleSubmit(e)}
            className="p-4 rounded-xl bg-slate-50 border border-slate-200 space-y-3"
          >
            <div className="grid grid-cols-1 md:grid-cols-4 gap-3">
              <input
                type="text"
                maxLength={MAX_PLANNER_TITLE_CHARS}
                value={schedTitle}
                onChange={(e) => setSchedTitle(e.target.value)}
                placeholder="Schedule title (optional)"
                aria-label="Schedule title"
                className="text-xs rounded-xl border border-slate-200 bg-white px-3 py-2"
              />
              <div>
                <label className="block text-[10px] font-semibold text-slate-500 mb-0.5">
                  Start Date
                </label>
                <input
                  type="date"
                  required
                  value={startDate}
                  onChange={(e) => setStartDate(e.target.value)}
                  aria-label="Schedule start date"
                  className="w-full text-xs rounded-xl border border-slate-200 bg-white px-3 py-1.5"
                />
              </div>
              <div>
                <label className="block text-[10px] font-semibold text-slate-500 mb-0.5">
                  End Date (max 90d span)
                </label>
                <input
                  type="date"
                  required
                  value={endDate}
                  onChange={(e) => setEndDate(e.target.value)}
                  aria-label="Schedule end date"
                  className="w-full text-xs rounded-xl border border-slate-200 bg-white px-3 py-1.5"
                />
              </div>
              <div>
                <label className="block text-[10px] font-semibold text-slate-500 mb-0.5">
                  Daily Minutes (5–720)
                </label>
                <input
                  type="number"
                  min={5}
                  max={720}
                  value={dailyMinutes}
                  onChange={(e) => setDailyMinutes(Number(e.target.value))}
                  aria-label="Daily study minutes"
                  className="w-full text-xs rounded-xl border border-slate-200 bg-white px-3 py-1.5"
                />
              </div>
            </div>

            {activeExams.length > 0 && (
              <div className="flex flex-wrap items-center gap-1.5">
                <span className="text-[11px] font-semibold text-slate-500">
                  Prioritize exams:
                </span>
                {activeExams.map((ex) => {
                  const selected = selectedExamIds.includes(ex.id);
                  return (
                    <button
                      key={ex.id}
                      type="button"
                      onClick={() => toggleScheduleExam(ex.id)}
                      className={`inline-flex items-center gap-1 px-2.5 py-1 rounded-full text-[11px] border ${
                        selected
                          ? 'bg-indigo-600 text-white border-indigo-600'
                          : 'bg-white text-slate-600 border-slate-200'
                      }`}
                    >
                      {selected && <Check className="h-3 w-3" />}
                      <span>
                        {ex.title} ({ex.exam_date})
                      </span>
                    </button>
                  );
                })}
              </div>
            )}

            <div className="flex flex-wrap items-center justify-between gap-2">
              <span className="inline-flex items-center gap-1 text-[11px] text-slate-500">
                <Globe className="h-3.5 w-3.5 text-slate-400" />
                Timezone: {timezoneName}
              </span>
              <div className="flex items-center gap-2">
                {planner.isGeneratingSchedule && (
                  <button
                    type="button"
                    onClick={planner.cancelGeneration}
                    className="inline-flex items-center gap-1 px-3 py-1.5 rounded-lg border border-slate-200 bg-white text-xs font-semibold text-slate-600"
                  >
                    <Square className="h-3 w-3 fill-slate-500" />
                    Cancel
                  </button>
                )}
                <button
                  type="submit"
                  disabled={planner.isGeneratingSchedule}
                  className="inline-flex items-center gap-1.5 px-4 py-2 rounded-xl bg-indigo-600 hover:bg-indigo-700 text-white text-xs font-semibold disabled:opacity-50 shadow-sm"
                >
                  {planner.isGeneratingSchedule ? (
                    <Loader2 className="h-3.5 w-3.5 animate-spin" />
                  ) : (
                    <Sparkles className="h-3.5 w-3.5" />
                  )}
                  <span>
                    {planner.isGeneratingSchedule
                      ? 'Generating Schedule...'
                      : 'Generate Study Schedule'}
                  </span>
                </button>
              </div>
            </div>
          </form>
        )}

        {/* Saved Schedules Selector & Active Schedule Timeline */}
        {planner.isLoading ? (
          <div className="py-10 text-center space-y-2" aria-busy="true">
            <Loader2 className="h-6 w-6 text-indigo-600 animate-spin mx-auto" />
            <p className="text-xs text-slate-500">Loading study schedules...</p>
          </div>
        ) : planner.loadError ? (
          <div
            role="alert"
            className="p-4 rounded-xl bg-rose-50 border border-rose-200 flex items-center justify-between text-xs text-rose-800"
          >
            <span>{planner.loadError}</span>
            <button
              type="button"
              onClick={planner.refresh}
              className="px-3 py-1.5 rounded-lg bg-rose-600 text-white font-semibold"
            >
              Retry
            </button>
          </div>
        ) : !schedule ? (
          <div className="py-8 px-4 text-center rounded-xl bg-slate-50 border border-dashed border-slate-200">
            <Calendar className="h-7 w-7 text-slate-300 mx-auto mb-2" />
            <p className="text-xs font-semibold text-slate-700">No saved study schedule yet</p>
            <p className="text-[11px] text-slate-400 mt-1">
              Use the generator form above to create a personalized multi-day calendar plan.
            </p>
          </div>
        ) : (
          <div className="space-y-5">
            {/* Schedule Controls & Progress Summary */}
            <div className="p-4 rounded-xl bg-slate-50 border border-slate-200/80 space-y-3">
              <div className="flex flex-wrap items-center justify-between gap-3">
                <div className="flex flex-wrap items-center gap-2">
                  {planner.schedules.length > 1 ? (
                    <select
                      aria-label="Select study schedule"
                      value={schedule.id}
                      onChange={(e) => planner.selectSchedule(e.target.value)}
                      className="text-xs font-bold text-slate-900 bg-white border border-slate-200 rounded-xl px-3 py-1.5"
                    >
                      {planner.schedules.map((s) => (
                        <option key={s.id} value={s.id}>
                          {s.title} ({s.status})
                        </option>
                      ))}
                    </select>
                  ) : (
                    <h4 className="text-sm font-bold text-slate-900">{schedule.title}</h4>
                  )}
                  <span className="text-[10px] font-semibold uppercase px-2 py-0.5 rounded-full bg-brand-50 text-brand-700 border border-brand-200">
                    {schedule.status}
                  </span>
                </div>

                <div className="flex flex-wrap items-center gap-2">
                  {schedule.missed_items_count > 0 && (
                    <button
                      type="button"
                      disabled={planner.isRescheduling}
                      onClick={() => void planner.rescheduleMissed()}
                      className="inline-flex items-center gap-1 px-3 py-1.5 rounded-lg bg-amber-600 hover:bg-amber-700 text-white text-[11px] font-semibold disabled:opacity-50"
                    >
                      {planner.isRescheduling ? (
                        <Loader2 className="h-3 w-3 animate-spin" />
                      ) : (
                        <RotateCcw className="h-3 w-3" />
                      )}
                      <span>Reschedule {schedule.missed_items_count} Missed</span>
                    </button>
                  )}

                  <button
                    type="button"
                    disabled={planner.isRegenerating}
                    onClick={() => void planner.regenerateActive()}
                    className="inline-flex items-center gap-1 px-3 py-1.5 rounded-lg border border-slate-200 bg-white hover:border-indigo-500 text-slate-700 text-[11px] font-semibold disabled:opacity-50"
                  >
                    {planner.isRegenerating ? (
                      <Loader2 className="h-3 w-3 animate-spin" />
                    ) : (
                      <RefreshCw className="h-3 w-3" />
                    )}
                    <span>Regenerate Future</span>
                  </button>

                  {confirmDeleteSchedId === schedule.id ? (
                    <div className="flex items-center gap-1">
                      <button
                        type="button"
                        disabled={Boolean(planner.busyScheduleIds[schedule.id])}
                        onClick={() =>
                          void planner.removeSchedule(schedule.id).then((ok) => {
                            if (ok) setConfirmDeleteSchedId(null);
                          })
                        }
                        className="px-2.5 py-1 rounded bg-rose-600 text-white text-[11px] font-semibold"
                      >
                        Confirm
                      </button>
                      <button
                        type="button"
                        onClick={() => setConfirmDeleteSchedId(null)}
                        className="px-2 py-1 rounded border border-slate-200 bg-white text-[11px]"
                      >
                        Cancel
                      </button>
                    </div>
                  ) : (
                    <button
                      type="button"
                      onClick={() => setConfirmDeleteSchedId(schedule.id)}
                      aria-label={`Delete schedule ${schedule.title}`}
                      className="p-1.5 rounded-lg text-slate-400 hover:text-rose-600 hover:bg-rose-50"
                    >
                      <Trash2 className="h-4 w-4" />
                    </button>
                  )}
                </div>
              </div>

              <div className="flex flex-wrap items-center justify-between gap-2 text-[11px] text-slate-500">
                <span>
                  {schedule.start_date} → {schedule.end_date} ({schedule.total_days} days •{' '}
                  {schedule.timezone_name})
                </span>
                <span>
                  <strong className="text-slate-800">
                    {schedule.total_completed_minutes} / {schedule.total_planned_minutes} min
                  </strong>{' '}
                  ({schedule.completion_percentage.toFixed(0)}%)
                </span>
              </div>

              <div className="h-2 rounded-full bg-slate-200/80 overflow-hidden">
                <div
                  className="h-full bg-emerald-500 transition-all"
                  style={{ width: `${schedule.completion_percentage}%` }}
                />
              </div>
            </div>

            {planner.isLoadingSchedule ? (
              <div className="py-10 text-center">
                <Loader2 className="h-5 w-5 text-indigo-600 animate-spin mx-auto" />
              </div>
            ) : (
              <div className="space-y-6">
                {/* Overdue / Missed Days */}
                {groupedDays.overdue.length > 0 && (
                  <div className="space-y-3">
                    <h4 className="text-xs font-bold uppercase tracking-wider text-rose-700">
                      Overdue / Missed Tasks ({schedule.missed_items_count})
                    </h4>
                    {groupedDays.overdue.map((day) => (
                      <DayScheduleBlock
                        key={day.id}
                        day={day}
                        labelSuffix="Overdue"
                        busyItemIds={planner.busyItemIds}
                        onUpdateTask={planner.updateTaskStatus}
                        onOpenTab={onOpenTab}
                      />
                    ))}
                  </div>
                )}

                {/* Today */}
                {groupedDays.today.length > 0 && (
                  <div className="space-y-3">
                    <h4 className="text-xs font-bold uppercase tracking-wider text-brand-700">
                      Today&apos;s Study Plan
                    </h4>
                    {groupedDays.today.map((day) => (
                      <DayScheduleBlock
                        key={day.id}
                        day={day}
                        labelSuffix="Today"
                        busyItemIds={planner.busyItemIds}
                        onUpdateTask={planner.updateTaskStatus}
                        onOpenTab={onOpenTab}
                      />
                    ))}
                  </div>
                )}

                {/* Upcoming Days */}
                {groupedDays.upcoming.length > 0 && (
                  <div className="space-y-3">
                    <h4 className="text-xs font-bold uppercase tracking-wider text-slate-500">
                      Upcoming Days ({groupedDays.upcoming.length})
                    </h4>
                    {groupedDays.upcoming.map((day) => (
                      <DayScheduleBlock
                        key={day.id}
                        day={day}
                        busyItemIds={planner.busyItemIds}
                        onUpdateTask={planner.updateTaskStatus}
                        onOpenTab={onOpenTab}
                      />
                    ))}
                  </div>
                )}

                {/* Completed Past Days */}
                {groupedDays.completedPast.length > 0 && (
                  <div className="space-y-3">
                    <h4 className="text-xs font-bold uppercase tracking-wider text-emerald-700">
                      Completed Past Days ({groupedDays.completedPast.length})
                    </h4>
                    {groupedDays.completedPast.map((day) => (
                      <DayScheduleBlock
                        key={day.id}
                        day={day}
                        busyItemIds={planner.busyItemIds}
                        onUpdateTask={planner.updateTaskStatus}
                        onOpenTab={onOpenTab}
                      />
                    ))}
                  </div>
                )}
              </div>
            )}
          </div>
        )}
      </div>
    </div>
  );
}

function DayScheduleBlock({
  day,
  labelSuffix,
  busyItemIds,
  onUpdateTask,
  onOpenTab,
}: {
  day: StudyScheduleDayResponse;
  labelSuffix?: string;
  busyItemIds: Record<string, boolean>;
  onUpdateTask: UseStudyPlannerResult['updateTaskStatus'];
  onOpenTab?: (tab: LearnMateNavTab) => void;
}) {
  return (
    <div className="rounded-2xl border border-slate-200/80 bg-slate-50/60 p-4 space-y-3">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="flex items-center gap-2">
          <span className="text-xs font-bold text-slate-900">
            {formatCalendarDate(day.plan_date)}
          </span>
          {labelSuffix && (
            <span className="text-[10px] font-bold px-2 py-0.5 rounded-full bg-white border border-slate-200 text-slate-700">
              {labelSuffix}
            </span>
          )}
        </div>
        <span className="text-[11px] text-slate-500">
          {day.completed_minutes}m done • {day.planned_minutes}m planned / {day.available_minutes}m
          capacity
        </span>
      </div>

      {day.items.length === 0 ? (
        <p className="text-[11px] text-slate-400">
          {day.available_minutes === 0
            ? 'Rest day configured (0 available minutes).'
            : 'No study tasks scheduled for this day.'}
        </p>
      ) : (
        <div className="space-y-2.5">
          {day.items.map((item) => (
            <StudyTaskCard
              key={item.id}
              item={item}
              isBusy={Boolean(busyItemIds[item.id])}
              onUpdateStatus={onUpdateTask}
              onOpenTab={onOpenTab}
            />
          ))}
        </div>
      )}
    </div>
  );
}
