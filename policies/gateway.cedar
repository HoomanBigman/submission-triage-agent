// Illustrative Cedar policies for the tool gateway (AgentCore Policy in the target design).
// The same rules are enforced in src/triage/gateway.py for the offline proof of concept.
// Entity, action and context names must follow the gateway's schema in the target account;
// treat this file as the specification to translate, not as deployable policy.
//
// Default: deny. Only the look-up tools below are permitted, only for the enrichment
// workload identity, and only for the case being processed. There is no send action.

permit (
  principal == Workload::"submission-triage-enrich",
  action == Action::"company_lookup",
  resource
) when {
  (!(context.input has name) || context.input.name == context.case.legal_name) &&
  (!(context.input has number) || context.input.number == context.case.company_number)
};

permit (
  principal == Workload::"submission-triage-enrich",
  action == Action::"peril_by_postcode",
  resource
) when {
  context.case.postcodes.contains(context.input.postcode)
};

permit (
  principal == Workload::"submission-triage-enrich",
  action == Action::"policy_search",
  resource
) when {
  context.case has verified_company_number &&
  context.input.company_number == context.case.verified_company_number
};

permit (
  principal == Workload::"submission-triage-enrich",
  action == Action::"claims_summary",
  resource
) when {
  context.case.known_policy_ids.contains(context.input.policy_id)
};

permit (
  principal == Workload::"submission-triage-enrich",
  action == Action::"guideline_search",
  resource
) when {
  context.guideline_version == context.current_guideline_version
};

// Belt and braces: even if a send tool were ever registered, the agent may not use it.
forbid (
  principal == Workload::"submission-triage-enrich",
  action == Action::"send_broker_email",
  resource
);
