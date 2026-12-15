import { BadGatewayException, GatewayTimeoutException } from '@nestjs/common';
import { readMetrics } from './assistant-metrics.js';

type AssistantResponse = {
  answer: string;
  sources: string[];
  metrics?: Record<string, unknown>;
};

export async function askAssistant(
  message: string,
  timeoutMs = 75_000,
): Promise<AssistantResponse> {
  const signal = AbortSignal.timeout(timeoutMs);
  try {
    const response = await fetch(
      new URL('/answer', process.env.AI_SERVICE_URL ?? 'http://127.0.0.1:8000'),
      {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ question: message }),
        signal,
      },
    );
    if (!response.ok) throw new Error('AI service request failed');

    const result: unknown = await response.json();
    if (
      !result ||
      typeof result !== 'object' ||
      !('answer' in result) ||
      typeof result.answer !== 'string' ||
      !result.answer.trim() ||
      !('sources' in result) ||
      !Array.isArray(result.sources) ||
      !result.sources.every((source: unknown) => typeof source === 'string')
    ) {
      throw new Error('Invalid AI service response');
    }
    return {
      answer: result.answer,
      sources: result.sources as string[],
      ...('metrics' in result ? { metrics: readMetrics(result.metrics) } : {}),
    };
  } catch {
    // Do not forward upstream bodies or exception details to the client.
    if (signal.aborted) {
      throw new GatewayTimeoutException('AI service timed out.');
    }
    throw new BadGatewayException('AI service is unavailable.');
  }
}
