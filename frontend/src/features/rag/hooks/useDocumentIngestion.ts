import { useEffect, useState } from 'react';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { ragApi } from '../../../api/endpoints';
import type { IngestJobResponse } from '../../../types';
import { DOCUMENTS_QUERY_KEY } from './useDocuments';

export function useDocumentIngestion() {
  const queryClient = useQueryClient();
  const [activeJobId, setActiveJobId] = useState<string | null>(null);

  const uploadMutation = useMutation({
    mutationFn: (file: File) => ragApi.uploadFile(file),
    onSuccess: (res) => {
      if (res.data?.job_id) {
        setActiveJobId(res.data.job_id);
      }
    },
  });

  const jobQuery = useQuery({
    queryKey: ['ingestJob', activeJobId],
    queryFn: () => (activeJobId ? ragApi.getJobStatus(activeJobId) : null),
    enabled: !!activeJobId,
    refetchInterval: (query) => {
      const data = query.state.data?.data as IngestJobResponse | undefined;
      if (!data) return 2000;
      if (data.status === 'COMPLETED' || data.status === 'FAILED') {
        return false;
      }
      return 2000;
    },
  });

  const jobStatus = jobQuery.data?.data?.status;
  useEffect(() => {
    // Dokumen baru muncul di katalog begitu ingest selesai
    if (jobStatus === 'COMPLETED') void queryClient.invalidateQueries({ queryKey: [DOCUMENTS_QUERY_KEY] });
  }, [jobStatus, queryClient]);

  const reset = () => {
    setActiveJobId(null);
    uploadMutation.reset();
  };

  return {
    upload: uploadMutation.mutate,
    isUploading: uploadMutation.isPending,
    uploadError: uploadMutation.error,
    job: jobQuery.data?.data,
    isPolling: jobQuery.isFetching,
    activeJobId,
    reset,
  };
}
