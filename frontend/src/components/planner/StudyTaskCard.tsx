import { useState } from 'react';
import {
  ArrowUpRight,
  CheckCircle2,
  Clock,
  Layers,
  Loader2,
  RotateCw,
  SkipForward,
} from 'lucide-react';
import type {
  StudyScheduleItemResponse,
  StudyScheduleItemStatus,
  StudyScheduleItemTransition,
} from '@/types/planner';
import {
  LearnMateNavTab,
  MAX_TASK_NOTES_CHARS,
  formatPlannerActionLabel,
  formatTaskStatusLabel,
  getPlannerActionTargetTab,
} from '@/utils/planner';

interface StudyTaskCardProps {
  item: StudyScheduleItemResponse;
  isBusy: boolean;
  onUpdateStatus: (
    itemId: string,
    status: StudyScheduleItemTransition,
    notes?: string,
  ) => Promise<boolean>;
  onOpenTab?: (tab: LearnMateNavTab) => void;
}

const PRIORITY_BADGE_CLASSES = {
  high: 'bg-rose-50 text-rose-700 border-rose-200',
  medium: 'bg-amber-50 text-amber-700 border-amber-200',
  low: 'bg-slate-100 text-slate-600 border-slate-200',
} as const;

const STATUS_BADGE_CLASSES: Record<StudyScheduleItemStatus, string> = {
  pending: 'bg-brand-50 text-brand-700 border-brand-200',
  completed: 'bg-emerald-50 text-emerald-700 border-emerald-200',
  skipped: 'bg-slate-100 text-slate-500 border-slate-200',
  rescheduled: 'bg-amber-50 text-amber-700 border-amber-200',
};

export function StudyTaskCard({
  item,
  isBusy,
  onUpdateStatus,
  onOpenTab,
}: StudyTaskCardProps) {
  const [showNotesInput, setShowNotesInput] = useState<boolean>(false);
  const [notes, setNotes] = useState<string>(item.notes || '');

  const targetTab = getPlannerActionTargetTab(item.action_type);
  const isActionable = item.status === 'pending';

  return (
    <div
      className={`p-3.5 rounded-xl border space-y-2.5 transition-colors ${
        item.status === 'completed'
          ? 'bg-emerald-50/40 border-emerald-200/70'
          : item.status === 'skipped'
            ? 'bg-slate-50 border-slate-200/70 opacity-80'
            : 'bg-white border-slate-200/80 shadow-sm'
      }`}
    >
      <div className="flex flex-wrap items-start justify-between gap-2">
        <div className="min-w-0 space-y-1">
          <div className="flex flex-wrap items-center gap-1.5">
            <span className="text-[10px] font-semibold px-2 py-0.5 rounded-full bg-indigo-50 text-indigo-700 border border-indigo-100">
              {formatPlannerActionLabel(item.action_type)}
            </span>
            <span
              className={`text-[10px] font-semibold uppercase px-2 py-0.5 rounded-full border ${PRIORITY_BADGE_CLASSES[item.priority]}`}
            >
              {item.priority}
            </span>
            <span
              className={`text-[10px] font-semibold px-2 py-0.5 rounded-full border ${STATUS_BADGE_CLASSES[item.status]}`}
            >
              {formatTaskStatusLabel(item.status)}
            </span>
            {item.reschedule_count > 0 && (
              <span className="inline-flex items-center gap-1 text-[10px] px-2 py-0.5 rounded-full bg-amber-50 text-amber-800 border border-amber-200">
                <RotateCw className="h-2.5 w-2.5" />
                Moved {item.reschedule_count}x
                {item.original_date ? ` (from ${item.original_date})` : ''}
              </span>
            )}
          </div>

          <p className="text-xs font-bold text-slate-900">{item.title}</p>
          <p className="text-[11px] text-slate-500 leading-relaxed">{item.reason}</p>
        </div>

        <div className="flex items-center gap-2 shrink-0 text-[11px] text-slate-500">
          <span className="inline-flex items-center gap-1 font-semibold px-2 py-1 rounded-lg bg-slate-50 border border-slate-200/80">
            <Clock className="h-3 w-3 text-slate-400" />
            {item.estimated_minutes}m
          </span>
        </div>
      </div>

      {/* SM-2 live validation metadata */}
      {(item.live_due_cards !== null || !item.executable || item.topic) && (
        <div className="flex flex-wrap items-center gap-2 text-[11px]">
          {item.topic && (
            <span className="px-2 py-0.5 rounded bg-slate-100 text-slate-600">
              Topic: {item.topic}
            </span>
          )}
          {item.live_due_cards !== null && (
            <span className="inline-flex items-center gap-1 px-2 py-0.5 rounded bg-indigo-50 text-indigo-700 font-medium">
              <Layers className="h-3 w-3" />
              {item.live_due_cards} live SM-2 due cards
            </span>
          )}
          {!item.executable && (
            <span className="text-amber-700 font-medium">
              (Resource completed or no due cards currently remaining)
            </span>
          )}
        </div>
      )}

      {item.notes && (
        <p className="text-[11px] text-slate-600 bg-slate-50 px-2.5 py-1.5 rounded-lg border border-slate-100">
          <strong>Note:</strong> {item.notes}
        </p>
      )}

      {showNotesInput && isActionable && (
        <input
          type="text"
          value={notes}
          maxLength={MAX_TASK_NOTES_CHARS}
          onChange={(e) => setNotes(e.target.value)}
          placeholder="Optional completion or skip note..."
          aria-label={`Notes for ${item.title}`}
          className="w-full text-xs px-3 py-1.5 rounded-lg border border-slate-200 bg-slate-50 focus:bg-white focus:outline-none focus:ring-2 focus:ring-brand-500/20"
        />
      )}

      <div className="flex flex-wrap items-center justify-between gap-2 pt-1">
        <div className="flex flex-wrap items-center gap-1.5">
          {isActionable && (
            <>
              <button
                type="button"
                disabled={isBusy}
                onClick={() =>
                  void onUpdateStatus(item.id, 'completed', notes.trim() || undefined)
                }
                className="inline-flex items-center gap-1 px-2.5 py-1.5 rounded-lg bg-emerald-600 hover:bg-emerald-700 text-white text-[11px] font-semibold disabled:opacity-50 transition-colors"
              >
                {isBusy ? (
                  <Loader2 className="h-3 w-3 animate-spin" />
                ) : (
                  <CheckCircle2 className="h-3 w-3" />
                )}
                <span>Complete</span>
              </button>

              <button
                type="button"
                disabled={isBusy}
                onClick={() =>
                  void onUpdateStatus(item.id, 'skipped', notes.trim() || undefined)
                }
                className="inline-flex items-center gap-1 px-2.5 py-1.5 rounded-lg border border-slate-200 bg-white hover:bg-slate-50 text-slate-600 text-[11px] font-semibold disabled:opacity-50"
              >
                <SkipForward className="h-3 w-3" />
                <span>Skip</span>
              </button>

              <button
                type="button"
                onClick={() => setShowNotesInput((v) => !v)}
                className="px-2 py-1 text-[11px] text-slate-400 hover:text-slate-600"
              >
                {showNotesInput ? 'Hide Note' : '+ Add Note'}
              </button>
            </>
          )}
        </div>

        {onOpenTab && item.executable && (
          <button
            type="button"
            onClick={() => onOpenTab(targetTab)}
            className="inline-flex items-center gap-1 px-2.5 py-1.5 rounded-lg border border-brand-200 bg-brand-50 hover:bg-brand-100 text-brand-700 text-[11px] font-semibold transition-colors"
          >
            <span>Open Module</span>
            <ArrowUpRight className="h-3 w-3" />
          </button>
        )}
      </div>
    </div>
  );
}
