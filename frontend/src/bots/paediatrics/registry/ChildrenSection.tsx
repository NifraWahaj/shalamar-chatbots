import { useState } from 'react';

import { Button } from '@/components/ui/button';
import type { SectionProps } from '@/features/registry/sections';

import { useFamily } from './api';
import { ChildForm } from './ChildForm';
import { ChildList } from './ChildList';

/** The children on this number: with more MR numbers, "same child as" and their ages. */
export function ChildrenSection({ phone, section, onCodes, checked }: SectionProps) {
  const family = useFamily(phone);
  const [form, setForm] = useState<string | null>(null); // a child being corrected, or 'add'
  if (family.isError)
    return (
      <p role="alert" className="text-destructive text-sm">
        {family.error.message}
      </p>
    );
  if (!family.data) return <p className="text-muted-foreground text-xs">Loading…</p>;
  const f = family.data;
  const editing = f.children.find((c) => c.id === form);
  const done = () => setForm(null);
  return (
    <div className="grid gap-1.5">
      <ChildList
        f={f}
        section={section}
        onCodes={onCodes}
        editing={editing?.id ?? null}
        onEdit={(id) => setForm((o) => (o === id ? null : id))}
      />
      {editing && (
        <div className="border-t pt-2">
          <h4 className="mb-1 text-xs font-bold">Correct {editing.name}</h4>
          <ChildForm
            key={editing.id}
            family={f}
            child={editing}
            section={section}
            onDone={done}
            checked={checked}
          />
        </div>
      )}
      {form === 'add' ? (
        <div className="border-t pt-2">
          <h4 className="mb-1 text-xs font-bold">Add a child</h4>
          <ChildForm family={f} section={section} onDone={done} checked={checked} onCodes={onCodes} />
        </div>
      ) : (
        <Button size="sm" variant="outline" className="h-7 justify-self-start" onClick={() => setForm('add')}>
          Add child
        </Button>
      )}
    </div>
  );
}
