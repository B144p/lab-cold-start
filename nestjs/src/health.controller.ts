import { Controller, Get } from '@nestjs/common';
import { bootInfo } from './boot-info';
import { PrismaService } from './prisma.service';

@Controller('health')
export class HealthController {
  constructor(private readonly prisma: PrismaService) {}

  @Get()
  async health() {
    const item = await this.prisma.item.findUniqueOrThrow({
      where: { id: 1 },
    });
    return { ...bootInfo, item };
  }
}
