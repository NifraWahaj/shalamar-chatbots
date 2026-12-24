/**
 * One colour per role, wherever a role is shown (the account menu, Roles and permissions), kept
 * apart from the outcome colours (src/features/cases/colours.ts). A role without one here is grey.
 */
export const ROLE_COLOUR: Record<string, { accent: string; chip: string; dot: string }> = {
  doctor: { accent: 'border-t-[#1e5aa8]', chip: 'bg-[#e8f0fb] text-[#1e5aa8]', dot: 'bg-[#1e5aa8]' },
  viewer: { accent: 'border-t-[#5f7383]', chip: 'bg-[#eef2f5] text-[#4a5b68]', dot: 'bg-[#5f7383]' },
  registration_officer: {
    accent: 'border-t-[#0f7c74]',
    chip: 'bg-[#e4f4f2] text-[#0b6e67]',
    dot: 'bg-[#0f7c74]',
  },
  programme_lead: { accent: 'border-t-[#9a5b13]', chip: 'bg-[#fbf0e2] text-[#84490a]', dot: 'bg-[#9a5b13]' },
  system_admin: { accent: 'border-t-[#6b3fa0]', chip: 'bg-[#f1ebf8] text-[#6b3fa0]', dot: 'bg-[#6b3fa0]' },
};
const GREY = { accent: 'border-t-[#8a8f94]', chip: 'bg-[#f1f2f3] text-[#5a5f64]', dot: 'bg-[#8a8f94]' };

export const roleColour = (role: string) => ROLE_COLOUR[role] ?? GREY;
