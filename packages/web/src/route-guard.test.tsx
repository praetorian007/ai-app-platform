import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";

import { RequirePermission } from "./route-guard";
import { SessionContext } from "./session";

function renderWithPermissions(permissions: string[]) {
  render(
    <SessionContext.Provider
      value={{
        subject: "test-subject",
        displayName: "Test Person",
        actorType: "internal",
        permissions,
      }}
    >
      <RequirePermission anyOf={["record.read", "account.view"]} otherwise={<p>Not permitted</p>}>
        <p>Allowed</p>
      </RequirePermission>
    </SessionContext.Provider>,
  );
}

describe("RequirePermission", () => {
  it("shows the content to a person holding any of the permissions", () => {
    renderWithPermissions(["account.view"]);
    expect(screen.getByText("Allowed")).toBeInTheDocument();
  });

  it("shows the alternative to anyone else", () => {
    // A write permission never stands in for the read permission.
    renderWithPermissions(["record.write"]);
    expect(screen.getByText("Not permitted")).toBeInTheDocument();
    expect(screen.queryByText("Allowed")).not.toBeInTheDocument();
  });
});
