import { toast } from 'sonner';

import { useConfirm } from '@/components/confirm-context';

import { useRemoveFamily, useSetAccess, useSetLanguage, useStopProgramme } from './api';
import { fmtPhone } from './logic';

/** The actions on a number or a family that need a confirmation. */
export function useNumberActions() {
  const confirm = useConfirm();
  const access = useSetAccess();
  const remove = useRemoveFamily();
  const language = useSetLanguage();
  const stop = useStopProgramme();
  const failed = (e: Error) => toast.error(e.message);

  return {
    async switchOff(phone: string) {
      const ok = await confirm({
        title: `Switch off access for ${fmtPhone(phone)}?`,
        description: 'Chatbots stop answering this number immediately.',
        confirmLabel: 'Switch off',
        destructive: true,
      });
      if (ok) access.mutate({ phone, on: false }, { onError: failed });
    },
    switchOn(phone: string) {
      access.mutate({ phone, on: true }, { onError: failed });
    },
    /** English or Urdu. Not confirmed: it changes only how the chatbot writes, and one more
     *  click puts it back. A family can do this themselves by writing "urdu" or "english",
     *  but a family who cannot read the language they are in cannot be told that. */
    setLanguage(phone: string, lang: 'en' | 'ur') {
      language.mutate(
        { phone, language: lang },
        {
          onError: failed,
          onSuccess: () =>
            toast.success(`The chatbot will write to this family in ${lang === 'ur' ? 'Urdu' : 'English'}.`),
        },
      );
    },
    /** This number no longer uses this chatbot; the others on it carry on. */
    async stopChatbot(phone: string, programme: string, name: string) {
      const ok = await confirm({
        title: `Stop ${name} for ${fmtPhone(phone)}?`,
        description:
          'The family can no longer use it, and any code they have not used stops working at once. Their records are kept. A new code turns it on again.',
        confirmLabel: 'Stop chatbot',
        destructive: true,
      });
      if (ok) stop.mutate({ phone, programme }, { onError: failed });
    },
    async removeFamily(phone: string, onRemoved: () => void) {
      const ok = await confirm({
        title: 'Remove this family completely?',
        description:
          "This deletes every number's registration, the people on it, and all their conversations and answers. A backup is kept, and the removal is recorded in the Audit Log.",
        confirmLabel: 'Remove family',
        destructive: true,
      });
      if (ok) remove.mutate(phone, { onSuccess: onRemoved, onError: failed });
    },
  };
}
