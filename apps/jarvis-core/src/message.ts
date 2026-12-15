import { BadRequestException } from '@nestjs/common';

export function readMessage(body: unknown): string {
  if (
    !body ||
    typeof body !== 'object' ||
    !('message' in body) ||
    typeof body.message !== 'string' ||
    !body.message.trim() ||
    body.message.length > 2000 ||
    Object.keys(body).some((key) => key !== 'message')
  ) {
    throw new BadRequestException(
      'Provide only a message string of 1 to 2000 characters.',
    );
  }
  return body.message.trim();
}
