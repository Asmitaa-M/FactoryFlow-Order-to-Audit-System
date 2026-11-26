export type Role = "ADMIN" | "SALESMAN" | "PRODUCTION" | "AUDITOR" | "OWNER";
export interface User { id: number; username: string; full_name: string; role: Role }
/** API rows. Decimal values arrive as strings and are only formatted, never used for accounting maths. */
export type Row = Record<string, any>;
