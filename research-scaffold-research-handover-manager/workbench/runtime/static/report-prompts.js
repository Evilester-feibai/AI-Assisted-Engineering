// Shared by the local service and the self-contained HTML build.
class ReportPrompts extends HTMLElement {
  connectedCallback() {
    if (this.firstElementChild) return;
    this.innerHTML = `<details class="card reportPrompt"><summary>PPT 与海报提示词</summary>
      <p class="note">选择汇报形式，复制指令，并将已审阅的报告和图件一并交给多模态模型。</p>
      <label>汇报形式 <select><option value="ppt">答辩 PPT</option><option value="poster">学术海报</option><option value="revision">修订已有稿件</option></select></label>
      <label>提示词<textarea rows="9" readonly></textarea></label>
      <div class="actions"><button type="button" disabled>复制提示词</button><span role="status"></span></div></details>`;
    const details = this.querySelector('details');
    if (this.hasAttribute('word')) {
      const a = document.createElement('a');
      a.href = '/api/report-prompt';
      a.download = '';
      a.textContent = '下载完整 Word 文档';
      this.querySelector('.actions').append(a);
    }
    const select = this.querySelector('select');
    const area = this.querySelector('textarea');
    const button = this.querySelector('button');
    const status = this.querySelector('[role=status]');
    let parts;
    function showPrompt() {
      if (!parts) return;
      const poster = select.value === 'poster';
      const common = parts.common.replace('［受众］', '跨专业评委')
        .replace('［PPT 或海报］', poster ? '学术海报' : '答辩 PPT');
      area.value = select.value === 'revision' ? parts.revision :
        common + '\n\n' + (poster ? parts.poster.replace('［纸张尺寸、方向或主办方规格］','A1 竖版') :
          parts.ppt.replace('［时长］','5 分钟'));
      status.textContent = '';
      button.disabled = false;
    }
    let reading = false;
    details.addEventListener('toggle', async () => {
      if (!details.open || parts || reading) return;
      reading = true;
      status.textContent = '正在读取提示词…';
      try {
        const embedded = document.getElementById('reportPromptData');
        let source;
        if (embedded) source = JSON.parse(embedded.textContent);
        else {
          const response = await fetch('/汇报提示词.md');
          if (!response.ok) throw Error();
          source = await response.text();
        }
        const sections = source.split(/^## .+$/m).slice(1).map(s => s.trim());
        if (sections.length !== 4 || sections.some(s => !s)) throw Error();
        const [common, ppt, poster, revision] = sections;
        parts = {common, ppt, poster, revision};
        showPrompt();
      } catch {
        status.textContent = '读取失败，请收起后重新展开。';
      } finally { reading = false; }
    });
    select.addEventListener('change', showPrompt);
    button.addEventListener('click', async () => {
      const value = area.value;
      try {
        await navigator.clipboard.writeText(value);
      } catch {
        area.focus();
        area.select();
        try {
          if (!document.execCommand('copy')) throw Error();
        } catch {
          status.textContent = '已选中全文，可使用系统复制命令。';
          return;
        }
      }
      status.textContent = '已复制';
    });
  }
}
customElements.define('report-prompts', ReportPrompts);
