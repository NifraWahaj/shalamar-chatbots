import { when } from '@/lib/format';

import { useStudy } from './api';

/**
 * Clinical assessment, for any chatbot with a study (src/shalamar/study.py): the presenting complaint
 * if its chatbot gives it, the chatbot's result, and the doctor's own triage and findings, read only.
 * The examining doctor (Study Assessor) records them blind, on Clinician Assessment; nobody edits them here.
 */
export function StudyBar({ caseId }: { caseId: string }) {
  const view = useStudy(caseId);
  const v = view.data;
  if (!v) return null;
  const d = v.doctor;
  return (
    <section aria-label="Clinical assessment" className="bg-card rounded-lg border px-3 py-2 text-[13px]">
      <div className="text-muted-foreground text-[11px] font-bold tracking-wider uppercase">
        Clinical assessment
      </div>
      <dl className="mt-1 grid gap-x-3 gap-y-1 sm:grid-cols-[140px_1fr]">
        {v.opening != null && (
          <>
            <dt className="text-muted-foreground text-xs">Presenting complaint</dt>
            <dd className="whitespace-pre-line">{v.opening || '—'}</dd>
          </>
        )}
        <dt className="text-muted-foreground text-xs">Chatbot triage</dt>
        <dd>{v.chatbot?.label ?? 'In progress'}</dd>
        <dt className="text-muted-foreground text-xs">Clinician triage</dt>
        <dd>
          {d ? (
            <>
              {d.outcome && <b>{d.outcome.label}</b>}
              {d.hospital && <span className="block">Outcome: {d.hospital.label}</span>}
              {d.findings && <span className="block whitespace-pre-line">{d.findings}</span>}
              <span className="text-muted-foreground block text-xs">
                {d.by} · {when(d.at)}
              </span>
            </>
          ) : (
            <span className="text-muted-foreground">
              Pending. Recorded by the examining doctor on Clinician Assessment.
            </span>
          )}
        </dd>
      </dl>
    </section>
  );
}
