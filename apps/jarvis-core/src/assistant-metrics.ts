export function readMetrics(value: unknown): Record<string, unknown> {
  if (!value || typeof value !== 'object') throw new Error('Invalid metrics');
  const metrics = value as Record<string, unknown>;
  const result: Record<string, unknown> = {};
  if (
    typeof metrics.request_id !== 'string' ||
    !/^[a-f0-9]{32}$/.test(metrics.request_id)
  ) {
    throw new Error('Invalid request ID');
  }
  result.request_id = metrics.request_id;
  for (const key of [
    'input_privacy_ms',
    'embedding_ms',
    'retrieval_ms',
    'outbound_privacy_ms',
    'llm_generation_ms',
    'total_ms',
    'retrieved_source_count',
  ]) {
    const number = metrics[key];
    if (typeof number !== 'number' || !Number.isFinite(number) || number < 0)
      throw new Error('Invalid timing');
    result[key] = number;
  }
  for (const key of ['llm_called', 'external_request_blocked']) {
    if (typeof metrics[key] !== 'boolean') throw new Error('Invalid status');
    result[key] = metrics[key];
  }
  for (const key of ['input_redactions', 'outbound_redactions']) {
    const counts = metrics[key];
    if (!counts || typeof counts !== 'object' || Array.isArray(counts))
      throw new Error('Invalid redactions');
    if (
      Object.entries(counts).some(
        ([category, count]) =>
          !['CPR', 'EMAIL', 'PHONE', 'CARD', 'ADDRESS'].includes(category) ||
          !Number.isSafeInteger(count) ||
          count < 0,
      )
    )
      throw new Error('Invalid redactions');
    result[key] = counts;
  }
  if (
    !Array.isArray(metrics.similarity_scores) ||
    metrics.similarity_scores.some(
      (score: unknown) =>
        typeof score !== 'number' ||
        !Number.isFinite(score) ||
        score < -1 ||
        score > 1,
    )
  )
    throw new Error('Invalid similarity');
  result.similarity_scores = metrics.similarity_scores;
  return result;
}
