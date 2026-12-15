import { NestFactory } from '@nestjs/core';
import { AppModule } from './app.module.js';
import { loadCoreEnvironment } from './environment.js';

async function bootstrap() {
  loadCoreEnvironment();
  const app = await NestFactory.create(AppModule);
  await app.listen(
    process.env.PORT ?? process.env.CORE_PORT ?? 3000,
    '127.0.0.1',
  );
}
await bootstrap();
