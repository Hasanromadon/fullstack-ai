import { useMutation, useQueryClient } from '@tanstack/react-query';
import { feedbackApi } from '../../../api/endpoints';

export function useFeedback() {
  const queryClient = useQueryClient();

  return useMutation({
    mutationFn: ({
      query,
      answer,
      rating,
      comment,
      sessionId,
    }: {
      query: string;
      answer: string;
      rating: 'positive' | 'negative';
      comment?: string;
      sessionId?: string;
    }) => feedbackApi.submit(query, answer, rating, comment, sessionId),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['feedbackStats'] });
    },
  });
}
