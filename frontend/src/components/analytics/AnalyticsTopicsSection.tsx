import { Files, Target } from 'lucide-react';
import type {
  AnalyticsDocumentsResponse,
  AnalyticsTopicsResponse,
  MasteryLevel,
  TopicMasterySummary,
} from '@/types/analytics';
import { formatCategoryLabel, formatPercent } from '@/utils/analytics';

interface AnalyticsTopicsSectionProps {
  topicSummary: TopicMasterySummary;
  topics: AnalyticsTopicsResponse;
  documents: AnalyticsDocumentsResponse | null;
}

const MASTERY_BADGE_STYLES: Record<MasteryLevel, string> = {
  weak: 'bg-rose-50 text-rose-700 border-rose-200',
  moderate: 'bg-amber-50 text-amber-700 border-amber-200',
  strong: 'bg-emerald-50 text-emerald-700 border-emerald-200',
};

const MASTERY_BAR_STYLES: Record<MasteryLevel, string> = {
  weak: 'bg-rose-500',
  moderate: 'bg-amber-500',
  strong: 'bg-emerald-500',
};

export function AnalyticsTopicsSection({
  topicSummary,
  topics,
  documents,
}: AnalyticsTopicsSectionProps) {
  return (
    <section aria-labelledby="analytics-topics-heading" className="space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div>
          <h3
            id="analytics-topics-heading"
            className="text-sm font-bold text-slate-900 flex items-center gap-2"
          >
            <Target className="h-4 w-4 text-brand-600" />
            Topic Mastery &amp; Document Coverage
          </h3>
          <p className="text-xs text-slate-400">
            Ranked by adaptive weakness score and SM-2 retention status
          </p>
        </div>

        <div className="flex items-center gap-2 text-[11px]">
          <span className="px-2.5 py-1 rounded-full bg-rose-50 text-rose-700 border border-rose-200 font-semibold">
            {topicSummary.weak_count} Weak
          </span>
          <span className="px-2.5 py-1 rounded-full bg-amber-50 text-amber-700 border border-amber-200 font-semibold">
            {topicSummary.moderate_count} Moderate
          </span>
          <span className="px-2.5 py-1 rounded-full bg-emerald-50 text-emerald-700 border border-emerald-200 font-semibold">
            {topicSummary.strong_count} Strong
          </span>
        </div>
      </div>

      {/* Topic Breakdown List */}
      <div className="bg-white p-5 rounded-2xl border border-slate-200/80 shadow-sm">
        {topics.topics.length === 0 ? (
          <div className="py-8 text-center rounded-xl bg-slate-50 border border-dashed border-slate-200">
            <p className="text-xs font-semibold text-slate-600">No topic mastery data yet</p>
            <p className="text-[11px] text-slate-400 mt-1">
              Answer quiz questions or review flashcards to build per-topic mastery diagnostics.
            </p>
          </div>
        ) : (
          <div className="space-y-3">
            {topics.topics.map((item) => (
              <div
                key={item.topic}
                className="p-4 rounded-xl bg-slate-50/70 border border-slate-200/70 space-y-2.5"
              >
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <div className="min-w-0">
                    <div className="flex items-center gap-2 flex-wrap">
                      <span className="text-xs font-bold text-slate-900">{item.topic}</span>
                      <span
                        className={`text-[10px] font-semibold px-2 py-0.5 rounded-full border uppercase ${MASTERY_BADGE_STYLES[item.mastery_level]}`}
                      >
                        {item.mastery_level}
                      </span>
                      <span className="text-[10px] font-medium px-2 py-0.5 rounded-full bg-white text-slate-600 border border-slate-200">
                        Recommended: {formatCategoryLabel(item.recommended_difficulty)}
                      </span>
                    </div>
                    {item.source_filenames.length > 0 && (
                      <p className="text-[11px] text-slate-400 mt-0.5 truncate">
                        Sources: {item.source_filenames.join(', ')}
                      </p>
                    )}
                  </div>

                  <div className="text-right">
                    <span className="text-sm font-bold text-slate-900">
                      {item.mastery_percentage.toFixed(0)}%
                    </span>
                    <p className="text-[10px] text-slate-400">mastery</p>
                  </div>
                </div>

                <div className="h-2 rounded-full bg-slate-200/70 overflow-hidden">
                  <div
                    className={`h-full rounded-full ${MASTERY_BAR_STYLES[item.mastery_level]}`}
                    style={{ width: `${Math.min(100, Math.max(0, item.mastery_percentage))}%` }}
                  />
                </div>

                <div className="flex flex-wrap items-center justify-between gap-2 text-[11px] text-slate-500">
                  <span>
                    Quiz Accuracy:{' '}
                    <strong className="text-slate-700">
                      {formatPercent(item.quiz_accuracy, 0)}
                    </strong>{' '}
                    ({item.questions_correct}/{item.questions_answered})
                  </span>
                  <span>
                    Flashcards: <strong className="text-slate-700">{item.flashcards_known}/{item.flashcards_total}</strong> known •{' '}
                    <strong className={item.due_cards > 0 ? 'text-indigo-600' : 'text-slate-700'}>
                      {item.due_cards} due
                    </strong>
                    {item.overdue_cards > 0 ? ` (${item.overdue_cards} overdue)` : ''}
                    {item.avg_ease_factor !== null
                      ? ` • EF ${item.avg_ease_factor.toFixed(2)}`
                      : ''}
                  </span>
                </div>
              </div>
            ))}
          </div>
        )}
      </div>

      {/* Per-Document Coverage Table */}
      {documents && (
        <div className="bg-white p-5 rounded-2xl border border-slate-200/80 shadow-sm space-y-3">
          <div className="flex items-center justify-between">
            <h4 className="text-xs font-bold uppercase tracking-wider text-slate-500 flex items-center gap-1.5">
              <Files className="h-3.5 w-3.5 text-brand-600" />
              Course Document Coverage ({documents.total_documents})
            </h4>
          </div>

          {documents.documents.length === 0 ? (
            <p className="text-xs text-slate-400 py-4 text-center">
              No uploaded documents found yet.
            </p>
          ) : (
            <div className="overflow-x-auto">
              <table className="w-full text-left border-collapse text-xs">
                <thead>
                  <tr className="border-b border-slate-200 text-[11px] font-semibold text-slate-400 uppercase">
                    <th className="py-2 pr-3">Document</th>
                    <th className="py-2 px-3">Index</th>
                    <th className="py-2 px-3">Quiz Avg</th>
                    <th className="py-2 px-3">Cards Known</th>
                    <th className="py-2 px-3">Due</th>
                    <th className="py-2 pl-3 text-right">Notes / Tutor</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-100">
                  {documents.documents.map((doc) => (
                    <tr key={doc.document_id} className="hover:bg-slate-50/80">
                      <td className="py-2.5 pr-3">
                        <p className="font-semibold text-slate-800 truncate max-w-[220px]">
                          {doc.filename}
                        </p>
                        <p className="text-[10px] text-slate-400 uppercase">
                          {doc.file_type} • {doc.total_chunks} chunks
                        </p>
                      </td>
                      <td className="py-2.5 px-3">
                        <span className="px-2 py-0.5 rounded-full text-[10px] font-semibold bg-slate-100 text-slate-600">
                          {doc.index_status}
                        </span>
                      </td>
                      <td className="py-2.5 px-3 font-medium text-slate-700">
                        {formatPercent(doc.avg_quiz_percentage, 0)}
                      </td>
                      <td className="py-2.5 px-3 text-slate-600">
                        {doc.known_flashcards}/{doc.total_flashcards}
                        {doc.flashcard_mastery_pct !== null
                          ? ` (${doc.flashcard_mastery_pct.toFixed(0)}%)`
                          : ''}
                      </td>
                      <td className="py-2.5 px-3 font-medium text-indigo-600">
                        {doc.due_flashcards}
                      </td>
                      <td className="py-2.5 pl-3 text-right text-slate-500">
                        {doc.notes_count} notes • {doc.tutor_sessions_count} sessions
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </div>
      )}
    </section>
  );
}
