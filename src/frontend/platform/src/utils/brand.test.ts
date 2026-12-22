import { afterEach, describe, expect, it, vi } from "vitest";
import { withBrandBaseUrl } from "./brand";

afterEach(() => vi.unstubAllGlobals());

describe("withBrandBaseUrl cache-busting", () => {
    it("adds the cache version to built-in brand assets only", () => {
        vi.stubGlobal("__APP_ENV__", { BASE_URL: "" });
        expect(withBrandBaseUrl("/assets/bisheng/login-logo-small.png")).toBe(
            "/assets/bisheng/login-logo-small.png?v=20261222",
        );
        expect(withBrandBaseUrl("/api/files/custom-logo.png")).toBe("/api/files/custom-logo.png");
    });

    it("does not append the version twice", () => {
        vi.stubGlobal("__APP_ENV__", { BASE_URL: "" });
        expect(withBrandBaseUrl("/assets/bisheng/login-logo-small.png?v=20261222")).toBe(
            "/assets/bisheng/login-logo-small.png?v=20261222",
        );
    });
});
