import { BadGatewayException, GatewayTimeoutException } from '@nestjs/common';
import { askAssistant } from './assistant.js';

describe('AI HTTP client (mocked fetch)', () => {
  const fetchMock = vi.fn<typeof fetch>();

  beforeEach(() => {
    vi.stubGlobal('fetch', fetchMock);
    vi.stubEnv('AI_SERVICE_URL', 'http://127.0.0.1:8000');
  });

  afterEach(() => {
    vi.restoreAllMocks();
    vi.unstubAllGlobals();
    vi.unstubAllEnvs();
    fetchMock.mockReset();
  });

  it('sends a question with a timeout and returns only answer and sources', async () => {
    fetchMock.mockResolvedValue(
      Response.json({
        answer: 'Fem arbejdsdage.',
        sources: ['leave-policy.md'],
        extra: 'ignored',
      }),
    );
    expect(await askAssistant('Hvornår?')).toEqual({
      answer: 'Fem arbejdsdage.',
      sources: ['leave-policy.md'],
    });
    expect(fetchMock).toHaveBeenCalledWith(
      new URL('http://127.0.0.1:8000/answer'),
      expect.objectContaining({
        method: 'POST',
        body: JSON.stringify({ question: 'Hvornår?' }),
        signal: expect.any(AbortSignal),
      }),
    );
  });

  it.each([
    new Response('private upstream details', { status: 500 }),
    new Response('not json'),
    Response.json({ answer: 'ok', sources: [123] }),
    Response.json({ answer: '', sources: [] }),
  ])('rejects failed or malformed upstream responses', async (response) => {
    fetchMock.mockResolvedValue(response);
    await expect(askAssistant('Hvornår?')).rejects.toThrow(BadGatewayException);
  });

  it('handles connection errors without exposing details', async () => {
    fetchMock.mockRejectedValue(new Error('private upstream details'));
    await expect(askAssistant('Hvornår?')).rejects.toThrow(
      'AI service is unavailable.',
    );
  });

  it('reports an expired request as a gateway timeout', async () => {
    vi.spyOn(AbortSignal, 'timeout').mockReturnValue(AbortSignal.abort());
    fetchMock.mockRejectedValue(new DOMException('expired', 'TimeoutError'));
    await expect(askAssistant('Hvornår?')).rejects.toThrow(
      GatewayTimeoutException,
    );
  });

  it('rejects malformed upstream metrics', async () => {
    fetchMock.mockResolvedValue(
      Response.json({
        answer: 'Svar',
        sources: [],
        metrics: { question: 'must not be forwarded' },
      }),
    );
    await expect(askAssistant('Hvornår?')).rejects.toThrow(BadGatewayException);
  });
});
