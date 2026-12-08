/**
 * Small, strict readers for turning `unknown` JSON into typed values.
 *
 * Every reader throws `ShapeError` with the path of the offending field, so a backend change shows up
 * as one clear failure instead of `undefined` leaking into the UI. A cast only ever follows a runtime
 * check, so a value that does not fit is rejected rather than trusted.
 */

export class ShapeError extends Error {
  constructor(path: string, expected: string) {
    super(`Unexpected response shape at "${path}": expected ${expected}.`)
    this.name = 'ShapeError'
  }
}

export type JsonRecord = Record<string, unknown>

export function asRecord(value: unknown, path: string): JsonRecord {
  if (typeof value !== 'object' || value === null || Array.isArray(value)) {
    throw new ShapeError(path, 'an object')
  }
  return value as JsonRecord
}

const at = (path: string, key: string) => `${path}.${key}`

export function readString(record: JsonRecord, key: string, path: string): string {
  const value = record[key]
  if (typeof value !== 'string') throw new ShapeError(at(path, key), 'a string')
  return value
}

export function readNullableString(record: JsonRecord, key: string, path: string): string | null {
  const value = record[key]
  if (value === null || value === undefined) return null
  if (typeof value !== 'string') throw new ShapeError(at(path, key), 'a string or null')
  return value
}

export function readNumber(record: JsonRecord, key: string, path: string): number {
  const value = record[key]
  if (typeof value !== 'number' || !Number.isFinite(value)) {
    throw new ShapeError(at(path, key), 'a finite number')
  }
  return value
}

export function readNullableNumber(record: JsonRecord, key: string, path: string): number | null {
  const value = record[key]
  if (value === null || value === undefined) return null
  if (typeof value !== 'number' || !Number.isFinite(value)) {
    throw new ShapeError(at(path, key), 'a finite number or null')
  }
  return value
}

export function readBoolean(record: JsonRecord, key: string, path: string): boolean {
  const value = record[key]
  if (typeof value !== 'boolean') throw new ShapeError(at(path, key), 'true or false')
  return value
}

export function readArray(record: JsonRecord, key: string, path: string): unknown[] {
  const value = record[key]
  if (!Array.isArray(value)) throw new ShapeError(at(path, key), 'an array')
  return value as unknown[]
}

export function readOneOf<T extends string>(
  record: JsonRecord,
  key: string,
  allowed: readonly T[],
  path: string,
): T {
  const value = record[key]
  const match = allowed.find((candidate) => candidate === value)
  if (match === undefined) throw new ShapeError(at(path, key), `one of ${allowed.join(', ')}`)
  return match
}

export function readNullableOneOf<T extends string>(
  record: JsonRecord,
  key: string,
  allowed: readonly T[],
  path: string,
): T | null {
  const value = record[key]
  if (value === null || value === undefined) return null
  return readOneOf(record, key, allowed, path)
}

export function mapArray<T>(
  items: unknown[],
  path: string,
  read: (item: unknown, itemPath: string) => T,
): T[] {
  return items.map((item, index) => read(item, `${path}[${index}]`))
}
