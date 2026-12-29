import { Tabs, TabsContent, TabsList, TabsTrigger } from '@/components/ui/tabs';

import type { RegisterForm } from './api';

/** The study's sheet, one tab for each language it is written in. */
function Sheet({ sheet }: { sheet: RegisterForm['sheet'] }) {
  return (
    <Tabs defaultValue={sheet[0]?.language} className="mb-3">
      <b className="block">Read this sheet to the family, in their language</b>
      <TabsList>
        {sheet.map((s) => (
          <TabsTrigger key={s.language} value={s.language} lang={s.language}>
            {s.name}
          </TabsTrigger>
        ))}
      </TabsList>
      {sheet.map((s) => (
        <TabsContent key={s.language} value={s.language} className="max-h-64 overflow-y-auto">
          <div
            className="pe-2 text-start"
            dir={s.right_to_left ? 'rtl' : 'ltr'}
            lang={s.language}
            role="region"
            aria-label={`Sheet: ${s.name}`}
          >
            {s.points.map((p) => (
              <div key={p.heading} className="mb-2">
                <b className="block">{p.heading}</b>
                <p>{p.text}</p>
              </div>
            ))}
          </div>
        </TabsContent>
      ))}
    </Tabs>
  );
}

/**
 * Consent before anything is stored: what to read out for this chatbot, then the tick to use it and,
 * if it has a study, the optional tick for that.
 */
export function AskFirst({
  form,
  agreed,
  onChange,
  study,
  onStudy,
  disabled,
}: {
  form: RegisterForm;
  agreed: boolean;
  onChange: (agreed: boolean) => void;
  study: boolean;
  onStudy: (study: boolean) => void;
  disabled?: boolean;
}) {
  return (
    <div className="bg-muted rounded-lg p-3 text-[13px]">
      {form.sheet.length > 0 && <Sheet sheet={form.sheet} />}
      {form.ask_first.length > 0 && (
        <b className="block">{form.sheet.length > 0 ? 'Then ask' : 'Read this to the family first'}</b>
      )}
      {form.ask_first.map((said) => (
        <p
          key={said.language}
          className="mt-1 text-start"
          dir={said.right_to_left ? 'rtl' : 'ltr'}
          lang={said.language}
        >
          {said.text}
        </p>
      ))}
      <label className="mt-2 flex items-start gap-2 font-medium first:mt-0">
        <input
          type="checkbox"
          aria-label={`The family agreed: ${form.name}`}
          checked={agreed}
          disabled={disabled}
          onChange={(e) => onChange(e.target.checked)}
          className="mt-0.5 size-4"
        />
        The family agreed to use the chatbot
      </label>
      {form.study && (
        <label className="mt-2 flex items-start gap-2 font-medium">
          <input
            type="checkbox"
            aria-label={`Also agreed to the study: ${form.name}`}
            checked={study}
            disabled={disabled}
            onChange={(e) => onStudy(e.target.checked)}
            className="mt-0.5 size-4"
          />
          The family also agreed to the study (optional)
        </label>
      )}
    </div>
  );
}
