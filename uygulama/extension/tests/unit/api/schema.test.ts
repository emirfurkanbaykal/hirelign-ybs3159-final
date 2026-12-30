import fs from 'node:fs';
import path from 'node:path';
import { describe, expect, it } from 'vitest';
import { AnalyzeMineResponse } from '../../../src/lib/api/schema';

describe('AnalyzeMineResponse sözleşmesi', () => {
  it('zod sözleşme örneklerini doğru ayırır', () => {
    const examplesDir = path.resolve(__dirname, '../../../../contracts/examples');
    const okPath = path.resolve(
      __dirname,
      '../../../../contracts/examples/analyze-mine.ok.json',
    );
    const okData = JSON.parse(fs.readFileSync(okPath, 'utf-8')) as Record<
      string,
      unknown
    >;

    const okResult = AnalyzeMineResponse.safeParse(okData);
    expect(okResult.success).toBe(true);

    const badFiles = fs
      .readdirSync(examplesDir)
      .filter((dosya) => dosya.startsWith('analyze-mine.bad-'));
    expect(badFiles.length).toBeGreaterThanOrEqual(3);

    for (const badFile of badFiles) {
      const badData: unknown = JSON.parse(
        fs.readFileSync(path.join(examplesDir, badFile), 'utf-8'),
      );
      const badResult = AnalyzeMineResponse.safeParse(badData);
      expect(badResult.success).toBe(false);
    }

    const extraFieldResult = AnalyzeMineResponse.safeParse({
      ...okData,
      fazla: 1,
    });
    expect(extraFieldResult.success).toBe(false);
  });
});
