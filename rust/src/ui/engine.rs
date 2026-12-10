//! The pages behind the window: keeps each page's state, runs actions, searches, and collects what the window must
//! do next (toasts, dialogs, file pickers, clipboard, links, page changes, restarts).

use super::base::*;
use super::pages;
use serde_json::{json, Value};
use std::collections::HashMap;
use std::sync::mpsc::{channel, Receiver};
use std::sync::Arc;

pub struct Nav { pub key: String, pub title: String, pub icon: String, pub group: String, pub desc: String }

pub struct Engine {
    pub cx: Cx,
    pub nav: Vec<Nav>,
    pages: HashMap<String, Box<dyn Page>>,
    rx: Receiver<(String, Done)>,
    search: Option<HashMap<String, Vec<Value>>>,
    /// What the window should do after the last call: results with confirm / pick / goto / copy / open_url / relaunch.
    pub outbox: Vec<(String, Value)>,
}

impl Engine {
    pub fn new(wake: Arc<dyn Fn() + Send + Sync>) -> Engine {
        let cfg = crate::config::load_config();
        let os = crate::osdetect::current(&cfg);
        let (tx, rx) = channel();
        let nav = pages::page_keys(&os).into_iter().map(|k| Nav { key: k.into(), title: pages::title(k).into(), icon: pages::nav(k).0.into(),
                                                               group: pages::nav(k).1.into(), desc: pages::desc(k).into() }).collect();
        Engine { cx: Cx { os, toasts: vec![], dirty: vec![], jobs: false, restyled: false, check_updates: false, tx, wake }, nav, pages: HashMap::new(), rx, search: None, outbox: vec![] }
    }

    fn page(&mut self, key: &str) -> Option<&mut Box<dyn Page>> {
        if !self.pages.contains_key(key) { self.pages.insert(key.into(), pages::make(key)?); }
        self.pages.get_mut(key)
    }

    pub fn sections(&mut self, key: &str) -> Vec<Value> {
        let cx = &mut self.cx as *mut Cx;
        match self.page(key) {
            // a page that fails shows why instead of going blank
            Some(p) => match std::panic::catch_unwind(std::panic::AssertUnwindSafe(|| p.sections(unsafe { &mut *cx }))) {
                Ok(s) => s,
                Err(e) => vec![sec0("", vec![json!({"id": "err", "type": "info", "tone": "warn", "icon": "dialog-warning-symbolic",
                    "title": "This page failed to load", "subtitle": panic_text(&e)})])],
            },
            None => vec![],
        }
    }

    pub fn live(&mut self, key: &str) -> u64 { if self.nav.iter().any(|n| n.key == key) { self.page(key).map(|p| p.live()).unwrap_or(0) } else { 0 } }

    pub fn left(&mut self, key: &str) { if let Some(p) = self.pages.get_mut(key) { p.left(); } }

    pub fn act(&mut self, key: &str, rid: &str, value: &Value) -> Value {
        let cx = &mut self.cx as *mut Cx;
        let r = match self.page(key) {
            Some(p) => std::panic::catch_unwind(std::panic::AssertUnwindSafe(|| {
                match p.act(unsafe { &mut *cx }, rid, value) {
                    Some(r) => r,
                    None => { p.drafts().insert(rid.into(), value.clone()); ok() }
                }
            })).unwrap_or_else(|e| json!({"toast": format!("Failed: {}", panic_text(&e)), "reload": true})),
            None => quiet(),
        };
        self.result(key, r.clone());
        r
    }

    fn result(&mut self, key: &str, r: Value) {
        if let Some(t) = r.get("toast").and_then(|t| t.as_str()) { self.cx.toast(t); }
        if r.get("confirm").is_some() || r.get("pick").is_some() || r.get("goto").is_some() || r.get("copy").is_some()
            || r.get("open_url").is_some() || r.get("relaunch").is_some() {
            self.outbox.push((key.into(), r));
        }
        self.cx.dirty(key);  // controls always show what the page says now
    }

    /// Run finished background work and timers. Returns true if anything ran.
    pub fn drain(&mut self) -> bool {
        let mut any = false;
        while let Ok((key, done)) = self.rx.try_recv() {
            any = true;
            let cx = &mut self.cx as *mut Cx;
            if let Some(p) = self.page(&key) {
                let pp: &mut dyn Page = p.as_mut();
                if std::panic::catch_unwind(std::panic::AssertUnwindSafe(|| done(pp, unsafe { &mut *cx }))).is_err() { self.cx.toast("Failed"); }
            }
        }
        any
    }

    /// Wait for background work (tests and the headless runner).
    pub fn wait(&mut self, ms: u64) {
        let end = std::time::Instant::now() + std::time::Duration::from_millis(ms);
        while std::time::Instant::now() < end {
            match self.rx.recv_timeout(std::time::Duration::from_millis(20)) {
                Ok((key, done)) => { let cx = &mut self.cx as *mut Cx; if let Some(p) = self.page(&key) { done(p.as_mut(), unsafe { &mut *cx }); } }
                Err(_) => {}
            }
        }
    }

    pub fn search(&mut self, q: &str) -> Vec<Value> {
        let q = q.trim().to_lowercase();
        if q.is_empty() { self.search = None; return vec![]; }
        if self.search.is_none() {  // read each page once per search, not once per keystroke
            let mut m = HashMap::new();
            let keys: Vec<String> = self.nav.iter().map(|n| n.key.clone()).collect();
            for k in keys {
                let cx = &mut self.cx as *mut Cx;
                let rows = self.page(&k).map(|p| std::panic::catch_unwind(std::panic::AssertUnwindSafe(|| p.search_rows(unsafe { &mut *cx }))).unwrap_or_default()).unwrap_or_default();
                m.insert(k, rows);
            }
            self.search = Some(m);
        }
        let words: Vec<&str> = q.split_whitespace().collect();
        let mut hits: Vec<(i32, String, String, String, String)> = vec![];
        for n in &self.nav {
            let text = format!("{} {} {}", n.title, pages::words(&n.key), n.desc).to_lowercase();
            if words.iter().all(|w| text.contains(w)) {
                hits.push((if n.title.to_lowercase().starts_with(&q) { 0 } else { 2 }, n.title.clone(), "Page".into(), n.key.clone(), String::new()));
            }
            for s in self.search.as_ref().unwrap().get(&n.key).cloned().unwrap_or_default() {
                let st = s.get("title").and_then(|x| x.as_str()).unwrap_or("").to_string();
                for r in s.get("rows").and_then(|x| x.as_array()).cloned().unwrap_or_default() {
                    let ty = r.get("type").and_then(|x| x.as_str()).unwrap_or("");
                    if ["process", "mono", "image", "buttons"].contains(&ty) { continue; }
                    let t = r.get("title").and_then(|x| x.as_str()).unwrap_or("").to_string();
                    let text = format!("{} {} {}", t, r.get("subtitle").and_then(|x| x.as_str()).unwrap_or(""), st).to_lowercase();
                    if !t.is_empty() && words.iter().all(|w| text.contains(w)) {
                        let tl = t.to_lowercase();
                        let rank = if tl.starts_with(&q) { 0 } else if tl.contains(&q) { 1 } else { 3 };
                        let wh = format!("{}{}", n.title, if st.is_empty() { String::new() } else { format!(" › {}", st) });
                        hits.push((rank, t, wh, n.key.clone(), r.get("id").and_then(|x| x.as_str()).unwrap_or("").into()));
                    }
                }
            }
        }
        hits.sort_by_key(|h| (h.0, h.1.chars().count()));
        let mut seen = std::collections::HashSet::new();
        let mut out = vec![];
        for (_, t, w, k, r) in hits {
            if seen.insert((k.clone(), r.clone(), t.clone())) { out.push(json!({"title": t, "where": w, "key": k, "row": r})); }
        }
        out.truncate(60);
        out
    }
}

fn panic_text(e: &Box<dyn std::any::Any + Send>) -> String {
    e.downcast_ref::<String>().cloned().or_else(|| e.downcast_ref::<&str>().map(|s| s.to_string())).unwrap_or_else(|| "unknown error".into())
}
