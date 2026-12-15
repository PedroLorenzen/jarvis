import {
  Body,
  Controller,
  Get,
  HttpCode,
  Post,
  UseGuards,
} from '@nestjs/common';
import { AppService } from './app.service.js';
import { askAssistant } from './assistant.js';
import { CliqAuthGuard } from './cliq-auth.guard.js';
import { readMessage } from './message.js';

@Controller()
export class AppController {
  constructor(private readonly appService: AppService) {}

  @Get()
  getHello(): string {
    return this.appService.getHello();
  }

  @Get('health')
  getHealth() {
    return { status: 'ok' };
  }

  @Post('assistant')
  @HttpCode(200)
  @UseGuards(CliqAuthGuard)
  async ask(@Body() body: unknown) {
    return askAssistant(readMessage(body));
  }
}
