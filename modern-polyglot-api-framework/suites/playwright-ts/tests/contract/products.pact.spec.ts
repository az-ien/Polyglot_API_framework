import { expect, test } from "@playwright/test";
import path from "path";
import { MatchersV3, PactV4, SpecificationVersion } from "@pact-foundation/pact";
import { frameworkRoot } from "../../support/environment";

const { eachLike, integer, number, string } = MatchersV3;

const provider = new PactV4({
  consumer: "polyglot-playwright-consumer",
  provider: "dummyjson-products",
  dir: path.join(frameworkRoot(), "shared-data", "pacts"),
  spec: SpecificationVersion.SPECIFICATION_VERSION_V3,
  logLevel: "warn",
});

test.describe("products consumer contract", () => {
  test("GET /products agrees a paged product list", async () => {
    test.setTimeout(120_000);

    await provider
      .addInteraction()
      .uponReceiving("a request for the first product page")
      .withRequest("GET", "/products", (builder) => {
        builder.query({ limit: "1" });
      })
      .willRespondWith(200, (builder) => {
        builder.jsonBody({
          products: eachLike({
            id: integer(1),
            title: string("Essence Mascara Lash Princess"),
            price: number(9.99),
          }),
          total: integer(194),
          skip: integer(0),
          limit: integer(1),
        });
      })
      .executeTest(async (mockServer) => {
        const response = await fetch(`${mockServer.url}/products?limit=1`);
        expect(response.status).toBe(200);
        const body = (await response.json()) as {
          products: Array<{ id: number; title: string; price: number }>;
          total: number;
          limit: number;
        };
        expect(body.products.length).toBeGreaterThan(0);
        expect(body.products[0].id).toEqual(expect.any(Number));
        expect(body.products[0].title.length).toBeGreaterThan(0);
        expect(typeof body.products[0].price).toBe("number");
        expect(body.total).toBeGreaterThan(0);
        expect(body.limit).toBe(1);
      });
  });
});
