import { Test, TestingModule } from '@nestjs/testing';
import { INestApplication } from '@nestjs/common';
import request from 'supertest';
import { App } from 'supertest/types.js';
import { AppModule } from './../src/app.module.js';

describe('AppController (e2e)', () => {
  let app: INestApplication<App>;

  beforeEach(async () => {
    vi.stubEnv('ZOHO_CLIQ_API_TOKEN', 'a'.repeat(64));
    const moduleFixture: TestingModule = await Test.createTestingModule({
      imports: [AppModule],
    }).compile();

    app = moduleFixture.createNestApplication();
    await app.init();
  });

  it('/ (GET)', () => {
    return request(app.getHttpServer())
      .get('/')
      .expect(200)
      .expect('Hello World!');
  });

  it.each([
    [undefined, undefined],
    ['', undefined],
    ['malformed-token', undefined],
    ['a'.repeat(64), undefined],
    ['a'.repeat(64), 'invalid-header'],
  ])(
    'keeps /health public with only a liveness response',
    async (token, credential) => {
      vi.stubEnv('ZOHO_CLIQ_API_TOKEN', token);
      const fetchMock = vi.fn();
      vi.stubGlobal('fetch', fetchMock);
      const call = request(app.getHttpServer()).get('/health');
      if (credential !== undefined) call.set('X-Jarvis-Key', credential);
      await call.expect(200).expect({ status: 'ok' });
      expect(fetchMock).not.toHaveBeenCalled();
    },
  );

  it.each([
    {},
    { message: null },
    { message: 123 },
    { message: '' },
    { message: '  ' },
    { message: 'x'.repeat(2001) },
    { message: 'hej', extra: true },
  ])('rejects invalid assistant body %j', async (body) => {
    const fetchMock = vi.fn();
    vi.stubGlobal('fetch', fetchMock);
    try {
      await request(app.getHttpServer())
        .post('/assistant')
        .set('X-Jarvis-Key', 'a'.repeat(64))
        .send(body)
        .expect(400);
      expect(fetchMock).not.toHaveBeenCalled();
    } finally {
      vi.unstubAllGlobals();
    }
  });

  it('returns an answer and sources (mocked upstream)', async () => {
    const result = {
      answer: 'Fem arbejdsdage.',
      sources: ['leave-policy.md'],
    };
    vi.stubGlobal('fetch', vi.fn().mockResolvedValue(Response.json(result)));
    try {
      await request(app.getHttpServer())
        .post('/assistant')
        .set('X-Jarvis-Key', 'a'.repeat(64))
        .send({ message: 'Hvor langt er varslet?' })
        .expect(200)
        .expect(result);
    } finally {
      vi.unstubAllGlobals();
    }
  });

  it('returns 502 when the upstream is unavailable (mocked upstream)', async () => {
    vi.stubGlobal(
      'fetch',
      vi.fn().mockRejectedValue(new Error('private details')),
    );
    try {
      const response = await request(app.getHttpServer())
        .post('/assistant')
        .set('X-Jarvis-Key', 'a'.repeat(64))
        .send({ message: 'Hej' })
        .expect(502);
      expect(response.text).not.toContain('private details');
    } finally {
      vi.unstubAllGlobals();
    }
  });

  afterEach(async () => {
    vi.unstubAllEnvs();
    vi.unstubAllGlobals();
    await app.close();
  });

  describe.each(['/assistant', '/cliq/assistant'])(
    '%s token authentication',
    (route) => {
      it.each([undefined, 'wrong-key', 'z'.repeat(64), 'b'.repeat(64)])(
        'rejects unauthorized requests before processing',
        async (credential) => {
          const fetchMock = vi.fn();
          vi.stubGlobal('fetch', fetchMock);
          const call = request(app.getHttpServer()).post(route);
          if (credential !== undefined) call.set('X-Jarvis-Key', credential);
          const response = await call.send({ message: null }).expect(401);
          expect(response.text).not.toContain('a'.repeat(64));
          expect(fetchMock).not.toHaveBeenCalled();
        },
      );

      it.each([undefined, '', 'not-a-valid-token', 'z'.repeat(64)])(
        'fails closed when the server token is missing or malformed',
        async (token) => {
          vi.stubEnv('ZOHO_CLIQ_API_TOKEN', token);
          const fetchMock = vi.fn();
          vi.stubGlobal('fetch', fetchMock);
          const response = await request(app.getHttpServer())
            .post(route)
            .set('X-Jarvis-Key', 'a'.repeat(64))
            .send({ message: 'Hej' })
            .expect(503);
          if (token) expect(response.text).not.toContain(token);
          expect(fetchMock).not.toHaveBeenCalled();
        },
      );
    },
  );

  it('formats an authenticated Cliq response using the existing assistant client', async () => {
    vi.stubEnv('ZOHO_CLIQ_API_TOKEN', 'a'.repeat(64));
    const fetchMock = vi.fn().mockResolvedValue(
      Response.json({
        answer: 'Fem arbejdsdage.',
        sources: ['leave-policy.md'],
      }),
    );
    vi.stubGlobal('fetch', fetchMock);
    await request(app.getHttpServer())
      .post('/cliq/assistant')
      .set('X-Jarvis-Key', 'a'.repeat(64))
      .send({ message: 'Hvor langt er varslet?' })
      .expect(200)
      .expect({ text: 'Fem arbejdsdage.\nKilder: leave-policy.md' });
    expect(fetchMock).toHaveBeenCalledOnce();
    expect(fetchMock).toHaveBeenCalledWith(
      expect.any(URL),
      expect.objectContaining({
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ question: 'Hvor langt er varslet?' }),
      }),
    );
  });

  it('validates authenticated Cliq input', async () => {
    vi.stubEnv('ZOHO_CLIQ_API_TOKEN', 'a'.repeat(64));
    const fetchMock = vi.fn();
    vi.stubGlobal('fetch', fetchMock);
    await request(app.getHttpServer())
      .post('/cliq/assistant')
      .set('X-Jarvis-Key', 'a'.repeat(64))
      .send({ message: '' })
      .expect(400);
    expect(fetchMock).not.toHaveBeenCalled();
  });
});
