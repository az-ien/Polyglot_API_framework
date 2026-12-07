import { expect, test } from "@playwright/test";
import { loadEnvironment } from "../../support/environment";

const environment = loadEnvironment();

test.describe("DummyJSON auth and carts", () => {
  test("login returns an access token for the configured user", async ({ request }) => {
    const response = await request.post(environment.auth.loginPath, {
      data: {
        username: environment.auth.username,
        password: environment.auth.password,
        expiresInMins: environment.auth.expiresInMins,
      },
    });

    expect(response.status()).toBe(200);
    const body = await response.json();
    expect(body.accessToken).toEqual(expect.any(String));
    expect(body.accessToken.length).toBeGreaterThan(20);
    expect(body.refreshToken).toEqual(expect.any(String));
    expect(body.id).toEqual(expect.any(Number));
    expect(body.username).toBe(environment.auth.username);
    expect(body.email).toEqual(expect.any(String));
  });

  test("rejects a login that does not match a known user", async ({ request }) => {
    const response = await request.post(environment.auth.loginPath, {
      data: {
        username: "not-a-user",
        password: "invalid-password",
      },
    });

    expect(response.status()).toBe(400);
    const body = await response.json();
    expect(body.accessToken).toBeUndefined();
    expect(body.message).toEqual(expect.any(String));
  });

  test("returns carts for the authenticated user", async ({ request }) => {
    const login = await request.post(environment.auth.loginPath, {
      data: {
        username: environment.auth.username,
        password: environment.auth.password,
      },
    });
    expect(login.status()).toBe(200);
    const session = await login.json();

    const carts = await request.get(`${environment.resources.carts}/user/${session.id}?limit=5`);
    expect(carts.status()).toBe(200);
    const page = await carts.json();
    expect(page.total).toBeGreaterThan(0);
    expect(page.carts.length).toBeGreaterThan(0);
    expect(page.carts[0].userId).toBe(session.id);
    expect(page.carts[0].products.length).toBeGreaterThan(0);
    expect(page.carts[0].products[0]).toMatchObject({
      id: expect.any(Number),
      title: expect.any(String),
      price: expect.any(Number),
      quantity: expect.any(Number),
    });

    const catalog = await request.get(`${environment.resources.carts}?limit=1`);
    expect(catalog.status()).toBe(200);
    const catalogBody = await catalog.json();
    expect(catalogBody.carts.length).toBe(1);
    expect(catalogBody.limit).toBe(1);
  });
});
