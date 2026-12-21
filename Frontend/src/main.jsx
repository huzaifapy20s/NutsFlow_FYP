import React from "react";
import ReactDOM from "react-dom/client";
import { Provider } from "react-redux";
import { RouterProvider } from "react-router-dom";

import "./index.css";
import { router } from "./app/router";
import { store } from "./app/store";
import Notifications from "./components/common/Notifications";

ReactDOM.createRoot(document.getElementById("root")).render(
  <React.StrictMode>
    <Provider store={store}>
      <RouterProvider router={router} />
      <Notifications />
    </Provider>
  </React.StrictMode>
);
