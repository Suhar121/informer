// One line-icon set (lucide geometry), 18px, 1.5 stroke, colored by the text role around it.
type P = { className?: string; size?: number };
const S = (d: string) => ({ className, size = 18 }: P) => (
  <svg className={className} width={size} height={size} viewBox="0 0 24 24" fill="none" stroke="currentColor"
    strokeWidth="1.5" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
    <path d={d} />
  </svg>
);

const HANDSET = "M22 16.9v3a2 2 0 0 1-2.2 2 19.8 19.8 0 0 1-8.6-3.1 19.5 19.5 0 0 1-6-6A19.8 19.8 0 0 1 2.1 4.2 2 2 0 0 1 4.1 2h3a2 2 0 0 1 2 1.7c.1 1 .4 1.9.7 2.8a2 2 0 0 1-.5 2.1L8 9.9a16 16 0 0 0 6 6l1.3-1.3a2 2 0 0 1 2.1-.4c.9.3 1.8.6 2.8.7a2 2 0 0 1 1.7 2z";

export const IconTasks = S("M12 7v5l3 2M21 12a9 9 0 1 1-18 0 9 9 0 0 1 18 0z"); // clock: tasks are scheduled calls
export const IconChat = S("M21 12a8 8 0 0 1-11.6 7.1L4 20l1-4.6A8 8 0 1 1 21 12z");
export const IconHistory = S(HANDSET + "M15 3h6M15 7h6");
export const IconSettings = S("M4 6h10M18 6h2M4 12h4M12 12h8M4 18h12M20 18h0M14 4v4M8 10v4M16 16v4");
export const IconPhone = S(HANDSET);
export const IconPhoneIncoming = S(HANDSET + "M16 2v6h6M22 2l-6 6");
export const IconPhoneOutgoing = S(HANDSET + "M16 8l6-6M22 8V2h-6");
export const IconPhoneMissed = S(HANDSET + "M16 2l6 6M22 2l-6 6");
export const IconMic = S("M12 2a3 3 0 0 0-3 3v7a3 3 0 0 0 6 0V5a3 3 0 0 0-3-3zM19 10v2a7 7 0 0 1-14 0v-2M12 19v3");
export const IconMicOff = S("M2 2l20 20M9 9v3a3 3 0 0 0 5.1 2.1M15 9.3V5a3 3 0 0 0-5.9-.6M17 16.9A7 7 0 0 1 5 12v-2m14 0v2c0 .8-.1 1.5-.4 2.2M12 19v3");
export const IconPlus = S("M12 5v14M5 12h14");
export const IconSend = S("M5 12h14M13 6l6 6-6 6");
export const IconTrash = S("M3 6h18M8 6V4h8v2M19 6l-1 14H6L5 6M10 11v5M14 11v5");
export const IconBack = S("M15 18l-6-6 6-6");
export const IconKeyboard = S("M3 6h18v12H3zM7 10h.01M11 10h.01M15 10h.01M7 14h10");
