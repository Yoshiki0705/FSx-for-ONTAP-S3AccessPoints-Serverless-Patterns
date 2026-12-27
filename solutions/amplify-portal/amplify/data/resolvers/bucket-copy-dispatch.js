import { util } from "@aws-appsync/utils";

/**
 * Forward a bucket copy call (screen 5: copy between the portal's Access Points and S3 buckets).
 *
 * The identity fields come after the spread so they win over anything the caller put in params.
 * `groups` carries the caller's Cognito groups, which the function needs for the path boundary
 * and for refusing external callers. `execute` is forced to false: only the function's own
 * asynchronous invocation sets it, and a caller who sent it would skip the hand-off to the
 * 15-minute invocation and run the copy inside AppSync's 30 seconds.
 *
 * Written with the spread and explicit assignments rather than a loop over Object.keys: the
 * APPSYNC_JS runtime rejects the loop form with only "The code contains one or more errors".
 */
export function request(ctx) {
  const action = ctx.arguments.action;
  const params =
    typeof ctx.arguments.params === "string"
      ? JSON.parse(ctx.arguments.params)
      : ctx.arguments.params || {};
  const groups = ctx.identity.claims ? ctx.identity.claims["cognito:groups"] || [] : [];
  return {
    operation: "Invoke",
    payload: {
      ...params,
      action,
      execute: false,
      userId: ctx.identity.username,
      groups,
      invokedVia: "appsync",
    },
  };
}

export function response(ctx) {
  if (ctx.error) return util.error(ctx.error.message, ctx.error.type);
  return ctx.result;
}
