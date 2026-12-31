/**
 * practice.js — Tutor v10 学习者页面交互（零依赖、离线 file:// 可用）
 *
 * 支持的组件：
 *  1. .predict          预测选择题（单选锁定，刷新保留）
 *  2. .cloze            Tier 2 关键行补全（<input data-blank="0" data-accept="A|B">）
 *  3. .semantic-check   语义校验（TeachChecks[scenario] / SqlMini.run）
 *  4. .free             自由作答（本地保存，贴回对话由 Agent 判）
 *  5. .drill            可变题库（window.TeachDrills[name]）
 *  6. details.answer    答案揭示追踪（打开即记 revealed）
 *  7. .export-bar       导出 JSON / 清空本页作答
 *
 * 导出格式：[{task_id, kind, answer, correct, attempts, revealed, at, detail?}]
 */
(function () {
  'use strict';

  var KEY = 'teach-answers:' + location.pathname;
  var store = load();
  var untitled = 0;

  function load() {
    try {
      var parsed = JSON.parse(localStorage.getItem(KEY) || '{}');
      return parsed && typeof parsed === 'object' ? parsed : {};
    } catch (e) {
      return {};
    }
  }

  function persist() {
    try {
      localStorage.setItem(KEY, JSON.stringify(store));
    } catch (e) {
      /* 隐私模式等：仅内存保存 */
    }
  }

  function hhmm(iso) {
    var d = iso ? new Date(iso) : new Date();
    if (isNaN(d.getTime())) {
      return '--:--';
    }
    var h = String(d.getHours()).padStart(2, '0');
    var m = String(d.getMinutes()).padStart(2, '0');
    return h + ':' + m;
  }

  function taskIdOf(el) {
    var explicit = el.getAttribute('data-task');
    if (explicit) {
      return explicit;
    }
    var section = el.closest('section');
    var code = section ? section.querySelector('.label code') : null;
    if (code && code.textContent.trim()) {
      return code.textContent.trim();
    }
    untitled += 1;
    return 'untitled-' + untitled;
  }

  function attemptsOf(id) {
    return store[id] ? store[id].attempts || 0 : 0;
  }

  function record(id, kind, patch) {
    var r = store[id] || {
      task_id: id,
      kind: kind,
      answer: null,
      correct: null,
      attempts: 0,
      revealed: false,
      at: null
    };
    // Upgrade placeholder 'answer' kind when an interactive widget saves, preserving revealed
    if (kind && kind !== 'answer' && (!r.kind || r.kind === 'answer')) {
      r.kind = kind;
    }
    Object.keys(patch).forEach(function (k) {
      r[k] = patch[k];
    });
    r.at = new Date().toISOString();
    store[id] = r;
    persist();
    return r;
  }

  function setFeedback(box, ok, msg) {
    var fb = box.querySelector('.feedback');
    if (!fb) {
      return;
    }
    fb.textContent = msg;
    fb.className = 'feedback ' + (ok === null ? 'note' : ok ? 'ok' : 'bad');
  }

  function pick(box, selector, tag) {
    var found = box.querySelector(selector);
    if (found) {
      return found;
    }
    var created = document.createElement(tag);
    created.className = selector.slice(1);
    box.appendChild(created);
    return created;
  }

  /* 1. predict ------------------------------------------------------------ */
  function initPredict(box) {
    var id = taskIdOf(box);
    var correct = box.getAttribute('data-answer');
    if (correct === null) {
      console.error('practice.js: .predict 缺少 data-answer', box);
      return;
    }
    correct = String(correct);
    var buttons = box.querySelectorAll('button[data-choice]');

    function settle(choice, fromStore) {
      var ok = choice === correct;
      buttons.forEach(function (b) {
        var c = b.getAttribute('data-choice');
        b.disabled = true;
        b.classList.remove('correct', 'wrong');
        if (c === correct) {
          b.classList.add('correct');
        }
        if (!ok && c === choice) {
          b.classList.add('wrong');
        }
      });
      setFeedback(
        box,
        ok,
        ok ? box.getAttribute('data-ok') || '对。' : box.getAttribute('data-no') || '不对，看高亮选项。'
      );
      if (!fromStore) {
        record(id, 'predict', { answer: choice, correct: ok, attempts: attemptsOf(id) + 1 });
      }
    }

    buttons.forEach(function (btn) {
      btn.addEventListener('click', function () {
        settle(btn.getAttribute('data-choice'), false);
      });
    });

    var saved = store[id];
    if (saved && saved.kind === 'predict' && saved.answer !== null) {
      settle(String(saved.answer), true);
    }
  }

  /* 2. cloze (Tier 2 key-line fill-in-the-blank) -------------------------- */
  function normalizeBlank(str, caseSensitive) {
    var collapsed = String(str || '').trim().replace(/\s+/g, ' ');
    return caseSensitive ? collapsed : collapsed.toLowerCase();
  }

  function matchBlank(input, boxCaseSensitive) {
    var caseSensitive = boxCaseSensitive || input.hasAttribute('data-case-sensitive');
    var regexAttr = input.getAttribute('data-regex');
    var acceptAttr = input.getAttribute('data-accept');
    var val = normalizeBlank(input.value, caseSensitive);

    if (regexAttr) {
      try {
        var re = new RegExp(regexAttr, caseSensitive ? '' : 'i');
        return { graded: true, ok: re.test(String(input.value || '').trim()) };
      } catch (e) {
        return { graded: false, ok: null };
      }
    }
    if (acceptAttr !== null) {
      var alts = acceptAttr
        .split('|')
        .map(function (s) {
          return normalizeBlank(s, caseSensitive);
        })
        .filter(function (s) {
          return s.length > 0;
        });
      if (alts.length > 0) {
        return { graded: true, ok: alts.indexOf(val) !== -1 };
      }
    }
    return { graded: false, ok: null };
  }

  function initCloze(box) {
    var id = taskIdOf(box);
    var inputs = Array.prototype.slice.call(box.querySelectorAll('input[data-blank]'));
    var btn = box.querySelector('button[data-check]');
    if (!inputs.length) {
      return;
    }
    var boxCaseSensitive = box.hasAttribute('data-case-sensitive');

    function evaluate(fromStore) {
      var values = [];
      var graded = 0;
      var passed = 0;

      inputs.forEach(function (inp) {
        values.push(inp.value);
        inp.classList.remove('blank-ok', 'blank-bad');
        var res = matchBlank(inp, boxCaseSensitive);
        if (res.graded) {
          graded += 1;
          if (res.ok) {
            passed += 1;
            inp.classList.add('blank-ok');
          } else {
            inp.classList.add('blank-bad');
          }
        }
      });

      var overall = graded > 0 ? passed === graded : null;
      if (graded === 0) {
        setFeedback(box, null, '已保存（' + inputs.length + ' 处空位），计分以对话为准。');
      } else if (overall) {
        setFeedback(box, true, box.getAttribute('data-ok') || ('全部通过（' + passed + '/' + graded + '）。'));
      } else {
        setFeedback(
          box,
          false,
          box.getAttribute('data-no') || ('通过 ' + passed + '/' + graded + '，标红空位可修改后重试。')
        );
      }

      if (!fromStore) {
        record(id, 'cloze', {
          answer: values,
          correct: overall,
          attempts: attemptsOf(id) + 1
        });
      }
    }

    if (btn) {
      btn.addEventListener('click', function () {
        evaluate(false);
      });
    }
    inputs.forEach(function (inp) {
      inp.addEventListener('keydown', function (ev) {
        if (ev.key === 'Enter') {
          ev.preventDefault();
          evaluate(false);
        }
      });
    });

    var saved = store[id];
    if (saved && saved.kind === 'cloze' && Array.isArray(saved.answer)) {
      inputs.forEach(function (inp, i) {
        if (typeof saved.answer[i] === 'string') {
          inp.value = saved.answer[i];
        }
      });
      evaluate(true);
    }
  }

  /* 3. semantic-check ----------------------------------------------------- */
  function runCheck(scenario, text) {
    if (window.TeachChecks && typeof window.TeachChecks[scenario] === 'function') {
      return window.TeachChecks[scenario](text);
    }
    if (window.SqlMini && typeof window.SqlMini.run === 'function') {
      return window.SqlMini.run(scenario, text);
    }
    return null;
  }

  function initSemantic(box) {
    var id = taskIdOf(box);
    var scenario = box.getAttribute('data-scenario');
    var btn = box.querySelector('button[data-run]');
    var ta = box.querySelector('textarea');
    var out = box.querySelector('.result-view');
    if (!btn || !ta) {
      return;
    }
    var saved = store[id];
    if (saved && saved.kind === 'semantic' && typeof saved.answer === 'string') {
      ta.value = saved.answer;
    }
    btn.addEventListener('click', function () {
      var result = null;
      try {
        result = runCheck(scenario, ta.value);
      } catch (err) {
        var msg = err && err.message ? err.message : String(err);
        if (out) {
          out.textContent = msg;
        }
        setFeedback(box, false, '校验器执行出错，作答已保存：' + msg);
        record(id, 'semantic', { answer: ta.value, correct: null, attempts: attemptsOf(id) + 1 });
        return;
      }
      if (!result) {
        var savedRec = record(id, 'semantic', {
          answer: ta.value,
          correct: null,
          attempts: attemptsOf(id) + 1
        });
        setFeedback(box, null, '已保存 ' + hhmm(savedRec.at) + '；本页未加载校验器，贴回对话由 Agent 判。');
        return;
      }
      if (out) {
        if (result.rows && window.SqlMini && window.SqlMini.renderRows) {
          out.textContent = window.SqlMini.renderRows(result.rows);
        } else {
          out.textContent = result.output || '';
        }
      }
      setFeedback(box, !!result.ok, result.message || (result.ok ? '通过。' : '未通过。'));
      record(id, 'semantic', { answer: ta.value, correct: !!result.ok, attempts: attemptsOf(id) + 1 });
    });
  }

  /* 4. free --------------------------------------------------------------- */
  function initFree(box) {
    var id = taskIdOf(box);
    var ta = box.querySelector('textarea');
    var btn = box.querySelector('button[data-save]');
    if (!ta || !btn) {
      return;
    }
    var saved = store[id];
    if (saved && saved.kind === 'free' && typeof saved.answer === 'string') {
      ta.value = saved.answer;
      setFeedback(box, null, '已保存 ' + hhmm(saved.at));
    }
    btn.addEventListener('click', function () {
      var r = record(id, 'free', { answer: ta.value, correct: null, attempts: attemptsOf(id) + 1 });
      setFeedback(box, null, '已保存 ' + hhmm(r.at) + '，计分以对话为准。');
    });
  }

  /* 5. drill -------------------------------------------------------------- */
  function mulberry32(seed) {
    return function () {
      seed = (seed + 0x6d2b79f5) | 0;
      var t = Math.imul(seed ^ (seed >>> 15), 1 | seed);
      t = (t + Math.imul(t ^ (t >>> 7), 61 | t)) ^ t;
      return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
    };
  }

  function initDrill(box) {
    var id = taskIdOf(box);
    var name = box.getAttribute('data-drill');
    var target = parseInt(box.getAttribute('data-target'), 10) || 5;
    var gen = window.TeachDrills && window.TeachDrills[name];
    if (typeof gen !== 'function') {
      // Preserve any static fallback content inside .drill
      var note = pick(box, '.feedback', 'div');
      note.className = 'feedback note';
      note.textContent = '未加载题库 window.TeachDrills["' + (name || '') + '"]。';
      return;
    }
    var rng = mulberry32((Date.now() ^ (id.length * 2654435761)) >>> 0);
    var saved = store[id];
    var stats = (saved && saved.detail) || { streak: 0, best: 0, correct_count: 0 };
    var prompt = pick(box, '.drill-prompt', 'div');
    var choices = pick(box, '.drill-choices', 'div');
    pick(box, '.feedback', 'div');
    var statsEl = pick(box, '.drill-stats', 'p');
    var next = box.querySelector('button[data-next]');
    if (!next) {
      next = document.createElement('button');
      next.type = 'button';
      next.setAttribute('data-next', '');
      next.textContent = '下一题';
      box.appendChild(next);
    }
    var current = null;

    function renderStats() {
      statsEl.textContent =
        '连对 ' + stats.streak + ' / 目标 ' + target +
        ' · 最佳 ' + stats.best +
        ' · 总答对 ' + stats.correct_count +
        (stats.best >= target ? ' · 已达标' : '');
    }

    function answer(i, btn) {
      var ok = typeof current.answer === 'number' ? i === current.answer : current.choices[i] === current.answer;
      choices.querySelectorAll('button').forEach(function (b) {
        b.disabled = true;
      });
      btn.classList.add(ok ? 'correct' : 'wrong');
      stats.streak = ok ? stats.streak + 1 : 0;
      if (ok) {
        stats.correct_count += 1;
      }
      stats.best = Math.max(stats.best, stats.streak);
      setFeedback(box, ok, (ok ? '对。' : '不对。') + (current.explain || ''));
      record(id, 'drill', {
        answer: current.choices[i],
        correct: stats.best >= target,
        attempts: attemptsOf(id) + 1,
        detail: { streak: stats.streak, best: stats.best, correct_count: stats.correct_count }
      });
      renderStats();
      next.disabled = false;
    }

    function nextQuestion() {
      current = gen(rng);
      prompt.textContent = current.prompt;
      choices.textContent = '';
      current.choices.forEach(function (c, i) {
        var b = document.createElement('button');
        b.type = 'button';
        b.textContent = c;
        b.setAttribute('data-choice', String(i));
        b.addEventListener('click', function () {
          answer(i, b);
        });
        choices.appendChild(b);
      });
      setFeedback(box, null, '');
      next.disabled = true;
    }

    next.addEventListener('click', nextQuestion);
    renderStats();
    nextQuestion();
  }

  /* 6. details.answer ----------------------------------------------------- */
  function initAnswer(det) {
    var id = taskIdOf(det);
    if (store[id] && store[id].revealed) {
      det.classList.add('revealed');
    }
    det.addEventListener('toggle', function () {
      if (!det.open) {
        return;
      }
      record(id, store[id] ? store[id].kind : 'answer', { revealed: true });
      det.classList.add('revealed');
    });
  }

  /* 7. export / reset (with file:// execCommand clipboard fallback) ------- */
  function exportAnswers() {
    var list = Object.keys(store).sort().map(function (k) {
      return store[k];
    });
    var json = JSON.stringify(list, null, 2);
    var out = document.querySelector('.export-out');
    if (out) {
      out.textContent = json;
    }
    return json;
  }

  function legacyCopy(text) {
    try {
      var ta = document.createElement('textarea');
      ta.value = text;
      ta.setAttribute('readonly', '');
      ta.style.position = 'fixed';
      ta.style.top = '-9999px';
      ta.style.left = '-9999px';
      document.body.appendChild(ta);
      ta.select();
      var ok = document.execCommand('copy');
      document.body.removeChild(ta);
      return !!ok;
    } catch (e) {
      return false;
    }
  }

  function initExport(btn) {
    var bar = btn.closest('.export-bar') || btn.parentNode;
    btn.addEventListener('click', function () {
      var json = exportAnswers();
      var hasOut = !!document.querySelector('.export-out');
      var manualMsg = hasOut
        ? '已生成，请从下方复制。'
        : '无法自动复制，请在控制台运行 TeachPractice.export() 获取。';

      function fallbackCopy() {
        if (legacyCopy(json)) {
          setFeedback(bar, null, '已复制到剪贴板，贴回对话即可。');
        } else {
          setFeedback(bar, null, manualMsg);
        }
      }

      if (navigator.clipboard && navigator.clipboard.writeText) {
        navigator.clipboard.writeText(json).then(
          function () {
            setFeedback(bar, null, '已复制到剪贴板，贴回对话即可。');
          },
          fallbackCopy
        );
      } else {
        fallbackCopy();
      }
    });
  }

  function initReset(btn) {
    btn.addEventListener('click', function () {
      if (!window.confirm('清空本页保存的作答？')) {
        return;
      }
      store = {};
      try {
        localStorage.removeItem(KEY);
      } catch (e) {
        /* 隐私模式等：忽略 */
      }
      location.reload();
    });
  }

  /* init ------------------------------------------------------------------ */
  function init() {
    document.querySelectorAll('.predict').forEach(initPredict);
    document.querySelectorAll('.cloze').forEach(initCloze);
    document.querySelectorAll('.semantic-check').forEach(initSemantic);
    document.querySelectorAll('.free').forEach(initFree);
    document.querySelectorAll('.drill').forEach(initDrill);
    document.querySelectorAll('details.answer').forEach(initAnswer);
    document.querySelectorAll('[data-export-answers]').forEach(initExport);
    document.querySelectorAll('[data-reset-answers]').forEach(initReset);
    document.querySelectorAll('.feedback').forEach(function (fb) {
      fb.setAttribute('role', 'status');
      fb.setAttribute('aria-live', 'polite');
      fb.setAttribute('aria-atomic', 'true');
    });
  }

  if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', init);
  } else {
    init();
  }

  window.TeachPractice = {
    export: exportAnswers,
    records: function () {
      return store;
    }
  };
})();
