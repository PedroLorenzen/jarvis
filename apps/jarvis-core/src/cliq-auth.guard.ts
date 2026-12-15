import { timingSafeEqual } from 'node:crypto';
import {
  Injectable,
  ServiceUnavailableException,
  UnauthorizedException,
} from '@nestjs/common';
import type { CanActivate, ExecutionContext } from '@nestjs/common';

@Injectable()
export class CliqAuthGuard implements CanActivate {
  canActivate(context: ExecutionContext): boolean {
    const expected = process.env.ZOHO_CLIQ_API_TOKEN;
    if (!expected || !/^[a-f0-9]{64}$/i.test(expected)) {
      throw new ServiceUnavailableException(
        'Cliq integration is not configured.',
      );
    }
    const request = context
      .switchToHttp()
      .getRequest<{ headers: Record<string, unknown> }>();
    const actual = request.headers['x-jarvis-key'];
    if (
      typeof actual !== 'string' ||
      !/^[a-f0-9]{64}$/i.test(actual) ||
      actual.length !== expected.length ||
      !timingSafeEqual(Buffer.from(actual), Buffer.from(expected))
    ) {
      throw new UnauthorizedException('Invalid integration credential.');
    }
    return true;
  }
}
