// 通过键盘和鼠标提交表单时都保留二次确认。
document.addEventListener("submit", (event) => {  // 后台所有表单都在提交时检查一次
  const button = event.submitter || event.target.querySelector("[data-confirm]");  // 优先用触发提交的按钮，没拿到就去表单里找
  const prompt = button?.dataset.confirm;  // 从按钮上读出确认提示
  if (prompt && !window.confirm(prompt.replace("{email}", () => button.dataset.email || ""))) {  // 把邮箱填进提示语，再看用户是否点了取消
    event.preventDefault();  // 取消后拦住这次提交
  }  // 没设提示或已确认的表单继续提交
});  // 表单提交时才执行上面的检查
