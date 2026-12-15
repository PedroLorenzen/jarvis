import { Module } from '@nestjs/common';
import { AppController } from './app.controller.js';
import { AppService } from './app.service.js';
import { CliqController } from './cliq.controller.js';
import { CliqAuthGuard } from './cliq-auth.guard.js';

@Module({
  imports: [],
  controllers: [AppController, CliqController],
  providers: [AppService, CliqAuthGuard],
})
export class AppModule {}
