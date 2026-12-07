import { useState } from 'react';
import {
  AlertTriangle,
  BookOpen,
  Bot,
  ChevronDown,
  ChevronUp,
  FileText,
  User,
} from 'lucide-react';
import type { Citation, LearningMessageRole } from '@/types/tutor';
import { formatCitationProvenance, formatSessionTimestamp } from '@/utils/tutor';

interface TutorMessageBubbleProps {
  role: LearningMessageRole;
  content: string;
  citations?: Citation[] | null;
  contextFound?: boolean | null;
  timestamp?: string;
}

export function TutorMessageBubble({
  role,
  content,
  citations,
  contextFound,
  timestamp,
}: TutorMessageBubbleProps) {
  const [showCitations, setShowCitations] = useState<boolean>(false);
  const isStudent = role === 'student';
  const validCitations = citations ?? [];

  if (isStudent) {
    return (
      <div className="flex justify-end gap-2.5">
        <div className="max-w-[82%] space-y-1 text-right">
          <div className="inline-block text-left px-4 py-3 rounded-2xl rounded-tr-sm bg-brand-600 text-white text-xs leading-relaxed shadow-sm whitespace-pre-wrap">
            {content}
          </div>
          {timestamp && (
            <p className="text-[10px] text-slate-400 pr-1">
              You • {formatSessionTimestamp(timestamp)}
            </p>
          )}
        </div>
        <div className="h-8 w-8 rounded-full bg-indigo-100 text-indigo-700 flex items-center justify-center shrink-0 mt-0.5">
          <User className="h-4 w-4" />
        </div>
      </div>
    );
  }

  return (
    <div className="flex items-start gap-2.5">
      <div className="h-8 w-8 rounded-xl bg-brand-50 border border-brand-200 text-brand-600 flex items-center justify-center shrink-0 mt-0.5">
        <Bot className="h-4 w-4" />
      </div>

      <div className="max-w-[85%] space-y-2 flex-1">
        <div className="px-4 py-3.5 rounded-2xl rounded-tl-sm bg-white border border-slate-200/80 shadow-sm space-y-3">
          {contextFound === false && (
            <div className="flex items-center gap-2 px-3 py-1.5 rounded-lg bg-amber-50 border border-amber-200 text-[11px] text-amber-800">
              <AlertTriangle className="h-3.5 w-3.5 text-amber-600 shrink-0" />
              <span>
                Insufficient matching context was found in the selected course materials.
              </span>
            </div>
          )}

          <div className="text-xs text-slate-800 leading-relaxed whitespace-pre-wrap">
            {content}
          </div>

          {validCitations.length > 0 && (
            <div className="pt-2 border-t border-slate-100">
              <button
                type="button"
                onClick={() => setShowCitations((open) => !open)}
                className="inline-flex items-center gap-1.5 text-[11px] font-semibold text-brand-700 hover:text-brand-800"
              >
                <BookOpen className="h-3.5 w-3.5" />
                <span>
                  {validCitations.length}{' '}
                  {validCitations.length === 1 ? 'Source Citation' : 'Source Citations'}
                </span>
                {showCitations ? (
                  <ChevronUp className="h-3.5 w-3.5" />
                ) : (
                  <ChevronDown className="h-3.5 w-3.5" />
                )}
              </button>

              {showCitations && (
                <div className="mt-2.5 space-y-2">
                  {validCitations.map((citation, idx) => (
                    <div
                      key={`${citation.chunk_id || citation.document_id}_${idx}`}
                      className="p-2.5 rounded-xl bg-slate-50 border border-slate-200/70 space-y-1 text-[11px]"
                    >
                      <div className="flex flex-wrap items-center justify-between gap-2">
                        <span className="font-bold text-slate-800 inline-flex items-center gap-1.5">
                          <FileText className="h-3.5 w-3.5 text-brand-600 shrink-0" />
                          {citation.filename}
                        </span>
                        {citation.similarity_score !== null && (
                          <span className="px-2 py-0.5 rounded-full bg-emerald-50 text-emerald-700 border border-emerald-200 text-[10px] font-semibold">
                            {Math.round(
                              Math.max(0, Math.min(1, citation.similarity_score)) * 100,
                            )}
                            % match
                          </span>
                        )}
                      </div>
                      <p className="text-[10px] font-medium text-brand-700">
                        {formatCitationProvenance(citation)}
                      </p>
                      <p className="text-slate-600 leading-relaxed whitespace-pre-line">
                        {citation.snippet}
                      </p>
                    </div>
                  ))}
                </div>
              )}
            </div>
          )}
        </div>

        {timestamp && (
          <p className="text-[10px] text-slate-400 pl-1">
            AI Study Tutor • {formatSessionTimestamp(timestamp)}
          </p>
        )}
      </div>
    </div>
  );
}
