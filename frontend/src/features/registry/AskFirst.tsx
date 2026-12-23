import type { RegisterForm } from './api';

/** Consent before anything is stored: what to read out for this chatbot, then the tick. */
export function AskFirst({
  form,
  agreed,
  onChange,
  disabled,
}: {
  form: RegisterForm;
  agreed: boolean;
  onChange: (agreed: boolean) => void;
  disabled?: boolean;
}) {
  const [english, urdu] = form.ask_first;
  return (
    <div className="bg-muted rounded-lg p-3 text-[13px]">
      {english && (
        <>
          <b className="block">Read this to the family first</b>
          <p className="mt-1">{english}</p>
        </>
      )}
      {urdu && (
        <p className="mt-1 text-right" dir="rtl" lang="ur">
          {urdu}
        </p>
      )}
      <label className="mt-2 flex items-start gap-2 font-medium first:mt-0">
        <input
          type="checkbox"
          aria-label={`The family agreed: ${form.name}`}
          checked={agreed}
          disabled={disabled}
          onChange={(e) => onChange(e.target.checked)}
          className="mt-0.5 size-4"
        />
        The family agreed
      </label>
    </div>
  );
}
