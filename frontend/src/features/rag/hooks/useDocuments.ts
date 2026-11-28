import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { ragApi } from '../../../api/endpoints';
import { getTenantId } from '../../../api/tenant';

const KEY = 'documents';

/** Daftar dokumen yang benar-benar terindeks di server (per tenant aktif) dan penghapusannya. */
export function useDocuments(enabled = true) {
  const queryClient = useQueryClient();
  const tenant = getTenantId();

  const query = useQuery({
    queryKey: [KEY, tenant],
    queryFn: ragApi.listDocuments,
    enabled,
    select: (res) => res.data?.documents ?? [],
  });

  const remove = useMutation({
    mutationFn: (doc: { source: string; tenant_id: string | null }) => ragApi.deleteDocument(doc.source, doc.tenant_id),
    onSuccess: () => queryClient.invalidateQueries({ queryKey: [KEY] }),
  });

  return {
    documents: query.data ?? [],
    isLoading: query.isLoading,
    error: query.error,
    refetch: query.refetch,
    remove: remove.mutate,
    removing: remove.isPending ? remove.variables : null,
    removeError: remove.error,
  };
}

export const DOCUMENTS_QUERY_KEY = KEY;
