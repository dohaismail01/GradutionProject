import { Link, RouterProvider, createBrowserRouter } from "react-router-dom";
import { AuthProvider } from "./auth/AuthContext";
import { RequireAuth, Shell } from "./components/Shell";
import Case from "./pages/Case";
import Home from "./pages/Home";
import Login from "./pages/Login";
import ModeChoice from "./pages/ModeChoice";
import Placement from "./pages/Placement";
import PlacementResult from "./pages/PlacementResult";
import Register from "./pages/Register";
import Review from "./pages/Review";

function NotFound() {
  return (
    <div className="page-head">
      <h1>Page not found</h1>
      <p className="lede">That address does not exist.</p>
      <Link className="btn btn-primary" to="/">Go to home</Link>
    </div>
  );
}

const router = createBrowserRouter([
  {
    element: <Shell />,
    children: [
      { path: "login", element: <Login /> },
      { path: "register", element: <Register /> },
      {
        element: <RequireAuth />,
        children: [
          { index: true, element: <Home /> },
          { path: "placement", element: <Placement /> },
          { path: "placement/result", element: <PlacementResult /> },
          { path: "case/new", element: <ModeChoice /> },
          { path: "case/:id", element: <Case /> },
          { path: "case/:id/review", element: <Review /> },
        ],
      },
      { path: "*", element: <NotFound /> },
    ],
  },
]);

export default function App() {
  return (
    <AuthProvider>
      <RouterProvider router={router} />
    </AuthProvider>
  );
}
