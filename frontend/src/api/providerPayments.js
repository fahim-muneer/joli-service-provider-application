
import { api } from "./client";

export const getProviderFinancialOverview = () =>
  api
    .get("/commissions/provider/financial-overview/")
    .then((response) => response.data);
