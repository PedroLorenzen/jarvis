import { Body, Controller, HttpCode, Post, UseGuards } from '@nestjs/common';
import { askAssistant } from './assistant.js';
import { CliqAuthGuard } from './cliq-auth.guard.js';
import { readMessage } from './message.js';

@Controller('cliq')
@UseGuards(CliqAuthGuard)
export class CliqController {
  @Post('assistant')
  @HttpCode(200)
  async ask(@Body() body: unknown) {
    // Deluge invokeurl has a documented 40-second limit.
    const result = await askAssistant(readMessage(body), 35_000);
    const references = result.sources.length
      ? result.sources.join(', ')
      : 'Ingen';
    return { text: `${result.answer}\nKilder: ${references}` };
  }
}
