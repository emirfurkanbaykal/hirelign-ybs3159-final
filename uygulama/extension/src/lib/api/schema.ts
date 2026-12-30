import { z } from 'zod';

const MineJobSchema = z
  .object({
    title: z.string().max(120).nullable(),
  })
  .strict();

const MineRequirementSchema = z
  .object({
    requirement: z.string().min(1),
    kind: z.enum(['mandatory', 'preferred']),
    type: z.enum(['skill', 'language', 'options', 'field_of_study']),
    status: z.enum(['matched', 'near_miss', 'level_unknown', 'missing']),
    closest: z.string().nullable(),
    similarity: z.number().min(0).max(1),
    evidence: z.string().nullable(),
    loss: z.number().int().min(0),
  })
  .strict()
  .superRefine((req, ctx) => {
    if (req.requirement.trim().length === 0) {
      ctx.addIssue({
        code: z.ZodIssueCode.custom,
        path: ['requirement'],
        message: 'requirement must not be blank',
      });
    }

    if (req.status === 'near_miss') {
      if (req.type !== 'skill' && req.type !== 'options') {
        ctx.addIssue({
          code: z.ZodIssueCode.custom,
          path: ['type'],
          message: 'near_miss requires type skill or options',
        });
      }
      if (req.closest === null || req.closest.trim().length === 0) {
        ctx.addIssue({
          code: z.ZodIssueCode.custom,
          path: ['closest'],
          message: 'near_miss requires non-empty closest',
        });
      }
    }

    if (req.status === 'level_unknown') {
      if (req.type !== 'language') {
        ctx.addIssue({
          code: z.ZodIssueCode.custom,
          path: ['type'],
          message: 'level_unknown requires type language',
        });
      }
      if (req.closest === null || req.closest.trim().length === 0) {
        ctx.addIssue({
          code: z.ZodIssueCode.custom,
          path: ['closest'],
          message: 'level_unknown requires non-empty closest',
        });
      }
    }

    if (req.status === 'matched') {
      if (req.evidence === null || req.evidence.trim().length === 0) {
        ctx.addIssue({
          code: z.ZodIssueCode.custom,
          path: ['evidence'],
          message: 'matched requires non-empty evidence',
        });
      }
      if (req.loss !== 0) {
        ctx.addIssue({
          code: z.ZodIssueCode.custom,
          path: ['loss'],
          message: 'matched requires loss 0',
        });
      }
    } else if (req.evidence !== null) {
      ctx.addIssue({
        code: z.ZodIssueCode.custom,
        path: ['evidence'],
        message: 'only matched status may include evidence',
      });
    }
  });

const MineExperienceSchema = z
  .object({
    required_years: z.number().int().min(0).nullable(),
    found_years: z.number().min(0).nullable(),
    verified: z.boolean(),
    multiplier: z.number().gt(0).max(1),
    loss: z.number().int().min(0),
  })
  .strict()
  .superRefine((exp, ctx) => {
    if (exp.multiplier >= 1 && exp.loss !== 0) {
      ctx.addIssue({
        code: z.ZodIssueCode.custom,
        path: ['loss'],
        message: 'loss must be 0 when multiplier is 1',
      });
    }
  });

const MineTextListSchema = z
  .array(z.string().trim().min(1).max(120))
  .max(40)
  .default([]);

const FazlaSayisiSchema = z.number().int().min(0).default(0);

const MinePostingTextsSchema = z.array(z.string());

/** İlanın okunan gereksinimleri; kaydederken olduğu gibi geri gönderilir. */
const MinePostingSchema = z
  .object({
    job_title: z.string().nullable(),
    mandatory_skills: MinePostingTextsSchema,
    preferred_skills: MinePostingTextsSchema,
    soft_skills: MinePostingTextsSchema,
    language_requirements: z.array(
      z
        .object({
          name: z.string(),
          level: z.enum(['A1', 'A2', 'B1', 'B2', 'C1', 'C2']).nullable(),
          required: z.boolean(),
        })
        .strict(),
    ),
    other_requirements: MinePostingTextsSchema,
    minimum_years_of_experience: z.number().min(0).nullable(),
    skill_alternatives: z.array(z.object({ options: MinePostingTextsSchema, open_ended: z.boolean() }).strict()),
    field_of_study: z
      .object({ fields: MinePostingTextsSchema, related_accepted: z.boolean(), required: z.boolean() })
      .strict()
      .nullable(),
    not_counted: MinePostingTextsSchema,
  })
  .strict();

export const AnalyzeMineResponse = z
  .object({
    schema_version: z.literal(2),
    score: z.number().int().min(0).max(100),
    band: z.enum(['red', 'yellow', 'green']),
    job: MineJobSchema,
    posting: MinePostingSchema,
    requirements: z.array(MineRequirementSchema),
    experience: MineExperienceSchema,
    evidence_version: z.string().regex(/^[0-9a-f]{16}$/),
    cache_hit: z.boolean(),
    unscored_requirements: MineTextListSchema,
    not_counted: MineTextListSchema,
    unscored_more_count: FazlaSayisiSchema,
    not_counted_more_count: FazlaSayisiSchema,
  })
  .strict();

export type AnalyzeMineData = z.infer<typeof AnalyzeMineResponse>;
export type MineRequirement = z.infer<typeof MineRequirementSchema>;
export type MineExperience = z.infer<typeof MineExperienceSchema>;
export type MinePosting = z.infer<typeof MinePostingSchema>;
export type MineJob = z.infer<typeof MineJobSchema>;
