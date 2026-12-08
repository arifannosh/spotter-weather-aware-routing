/** Error envelope returned by every failing backend endpoint (see backend `apps/core/exceptions.py`). */
export interface ApiErrorBody {
  error: {
    code: string
    message: string
    /** Present for validation errors: field name -> messages. */
    details?: unknown
  }
}
