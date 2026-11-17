import { useEffect, useState } from "react";
import Home from "./pages/Home";
import Restyle from "./pages/Restyle";
import JobPage from "./pages/JobPage";
import KeyGuide from "./pages/KeyGuide";
import TemplateGuide from "./pages/TemplateGuide";

function useHash(): string {
  const [hash, setHash] = useState(location.hash.slice(1) || "/");
  useEffect(() => {
    const on = () => {
      setHash(location.hash.slice(1) || "/");
      window.scrollTo(0, 0);
    };
    addEventListener("hashchange", on);
    return () => removeEventListener("hashchange", on);
  }, []);
  return hash;
}

export default function App() {
  const route = useHash();
  let page;
  if (route === "/lam-dep") page = <Restyle />;
  else if (route.startsWith("/viec/")) page = <JobPage id={route.slice(6)} />;
  else if (route === "/huong-dan-key") page = <KeyGuide />;
  else if (route === "/tim-template") page = <TemplateGuide />;
  else page = <Home />;

  return (
    <>
      <header className="topbar">
        <a href="#/" className="brand">
          <span className="brand-mark" aria-hidden="true" />
          Auto Slide
        </a>
        <nav className="topnav">
          <a href="#/huong-dan-key">Hướng dẫn lấy key</a>
          <a href="#/tim-template">Tìm template</a>
        </nav>
      </header>
      <main>{page}</main>
      <footer className="foot">
        File bạn tải lên chỉ được giữ tạm và tự xoá sau 24 giờ. Chữ trên slide được giữ nguyên, không bị AI viết lại.
      </footer>
    </>
  );
}
