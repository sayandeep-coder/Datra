/** In-memory hand-off of the first question from the welcome screen to the new chat route (never persisted, never in the URL). */
export interface PendingSend {
  conversationId: string;
  text: string;
  requestId: string;
}

let pending: PendingSend | null = null;

export const setPending = (p: PendingSend) => {
  pending = p;
};
export const peekPending = (conversationId: string): PendingSend | null => (pending && pending.conversationId === conversationId ? pending : null);
export const clearPending = (conversationId: string) => {
  if (pending?.conversationId === conversationId) pending = null;
};
