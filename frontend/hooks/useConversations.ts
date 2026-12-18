"use client";

import { useInfiniteQuery, useMutation, useQueryClient } from "@tanstack/react-query";
import { deleteConversation, listConversations, patchConversation } from "@/lib/api";

/** Sidebar history straight from PostgreSQL via the API (paginated by cursor). */
export function useConversations(q: string, archived = false) {
  return useInfiniteQuery({
    queryKey: ["conversations", { q, archived }],
    queryFn: ({ pageParam }) => listConversations({ cursor: pageParam, q: q || undefined, archived }),
    initialPageParam: null as string | null,
    getNextPageParam: (last) => last.next_cursor ?? null,
  });
}

export function useConversationActions() {
  const qc = useQueryClient();
  const invalidate = () => qc.invalidateQueries({ queryKey: ["conversations"] });
  return {
    rename: useMutation({ mutationFn: (v: { id: string; title: string }) => patchConversation(v.id, { title: v.title }), onSuccess: invalidate }),
    archive: useMutation({ mutationFn: (v: { id: string; archived: boolean }) => patchConversation(v.id, { archived: v.archived }), onSuccess: invalidate }),
    remove: useMutation({
      mutationFn: (id: string) => deleteConversation(id),
      onSuccess: (_d, id) => {
        qc.removeQueries({ queryKey: ["messages", id] });
        return invalidate();
      },
    }),
  };
}
