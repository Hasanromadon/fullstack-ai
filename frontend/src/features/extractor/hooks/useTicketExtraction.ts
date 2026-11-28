import { useMutation } from '@tanstack/react-query';
import { aiApi } from '../../../api/endpoints';
import type { ExtractRequest } from '../../../types';

export function useTicketExtraction() {
  return useMutation({
    mutationFn: (req: ExtractRequest) => aiApi.extract(req),
  });
}
