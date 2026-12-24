import { Injectable, OnModuleInit } from '@nestjs/common';
import { PrismaClient } from '@prisma/client';
import { bootInfo } from './boot-info';

@Injectable()
export class PrismaService extends PrismaClient implements OnModuleInit {
  async onModuleInit() {
    bootInfo.dbStartAt = Date.now();
    await this.$queryRaw`SELECT 1`;
    bootInfo.dbReadyAt = Date.now();
  }
}
