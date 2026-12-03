# ConvertX AI: Security model

## Threats and controls
| Threat | Control | Test |
|---|---|---|
| LLM executes code / shell / SQL / filesystem ops | There is no execution path. The only things that run are entries of `actions.REGISTRY` (21 typed functions). Model output is parsed as JSON and validated: unknown action ⇒ dropped, unknown param ⇒ rejected (`extra="forbid"`), file paths are never parameters | `test_llm_plan_cannot_invent_actions`, `test_workflow_rejects_unknown_action_and_bad_params`, `test_plan_rejects_dangerous_or_unknown_requests` |
| Prompt injection inside documents | Document text is fenced in random-tag blocks and labelled untrusted data; system instructions never contain document text; the model cannot trigger actions from chat (chat has no tools); plan/translate prompts never include document content | `test_injection_in_document_does_not_change_instructions` |
| Silent cloud upload | Router refuses cloud without `cloud_consent`; personal data additionally needs `sensitive_cloud_consent`; `provider=local` never falls back; consent is per request and not stored | `test_cloud_is_never_used_without_consent`, `test_sensitive_document_needs_second_consent_for_cloud`, `test_forced_local_never_falls_back_to_cloud` |
| API key exposure | Keys are `SecretStr`, server-side only; status endpoint omits keys and cloud URLs; UI has no key field | `test_status_never_leaks_cloud_key_or_url`, UI test |
| Cross-user access | Chat sessions and workflows need a 256-bit secret token (constant-time hash compare); wrong token and unknown id return the same 404 | `test_chat_sessions_are_isolated`, `test_workflow_progress_is_owned_by_creator` |
| Path leakage | Share links copy the file into a private store, serve by random token, return no paths; errors are sanitised | `test_share_link_qr_expiry_and_no_internal_paths`, `test_workflow_failure_is_reported_not_faked` |
| Upload abuse | Existing controls unchanged (size, extension, signature, zip-bomb, page/pixel caps, timeouts, rate limit). Health/Repair opt out of the *signature* check only (their job is to diagnose such files) and keep all others | existing 226 tests + health tests |
| Overwriting originals | Every operation writes a new file in a temp work dir | repair/redact tests |
| Rate-limit exhaustion by polling | Rate limit applies to mutating requests; reads are exempt | `test_polling_and_status_are_not_rate_limited_but_work_is` |

## Things deliberately **not** claimed
No malware detection, no PDF/UA or WCAG compliance, no handwriting accuracy, no "accuracy percentage", no guarantee that
PII detection is complete, no guarantee that machine translation is correct.

## Known residual risks
- A local model can still produce wrong answers; answers cite sources so users can check.
- Prompt-injection defences reduce, not eliminate, the chance of a model following document text; the blast radius is limited
  because the chat model has no tools.
- State is in memory: a restart drops sessions and share links (fails safe).
- Voice input via Web Speech sends audio to the *browser vendor*; the UI says so.
