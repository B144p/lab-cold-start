import { NestFactory } from '@nestjs/core';
import { AppModule } from './app.module';
import { bootInfo } from './boot-info';

async function bootstrap() {
  // abortOnError: false, so a failed database connect rejects here.
  const app = await NestFactory.create(AppModule, {
    logger: ['error'],
    abortOnError: false,
  });
  await app.listen(process.env.PORT ?? 8080, '0.0.0.0');
  bootInfo.readyAt = Date.now();
}

bootstrap().catch((error) => {
  console.error(error);
  process.exit(1);
});
