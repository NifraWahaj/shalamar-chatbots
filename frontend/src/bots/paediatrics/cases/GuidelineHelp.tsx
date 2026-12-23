import { QuestionHelpButton } from '@/features/cases/QuestionHelp';

import { useGuidelineHelp } from './api';

/** The "?" beside a question in the conversation, with what the IMNCI booklet says of it. */
export function HelpButton({ sign }: { sign: string }) {
  const help = useGuidelineHelp();
  return <QuestionHelpButton help={help.data?.[sign]} />;
}
