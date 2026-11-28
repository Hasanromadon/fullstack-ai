import { useMutation } from '@tanstack/react-query';
import { aiApi } from '../../../api/endpoints';
import type { AgentRequest } from '../../../types';

export function useAgentWorkflow() {
  return useMutation({
    mutationFn: (req: AgentRequest) => aiApi.agent(req),
  });
}
