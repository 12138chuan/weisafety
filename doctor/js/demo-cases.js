/* 医生端演示病例：结构与用户端问卷一一对应，方便对接真实接口时替换 */
window.DW_CASES = [
  {
    id: 'c-482913',
    room: '482913',
    createdAt: Date.now() - 12 * 60 * 1000,
    status: 'waiting',
    patient: { name: '林小满', sex: '女', age: 24, blood: 'A+', phone: '138 0000 1234', city: '上海市 黄浦区' },
    triage: {
      urgency: 'green',
      label: '目前没有急症信号',
      timing: '可以先观察，但要复查',
      direction: '胃食管反流病',
      dept: '消化内科',
      match: '线索匹配 82%',
      reasons: ['反酸', '灼痛', '打嗝', '反酸 3 个月以上', '夜间痛醒'],
      summary: '餐后与夜间反酸、胸骨后烧灼 3 个月，伴嗳气；无呕血黑便、无吞咽困难、无体重下降。'
    },
    intake: {
      chief: '反酸、烧心、打嗝',
      location: '心窝（上腹正中）',
      duration: '反复 3 个月以上',
      severity: 6,
      meal: '餐后加重',
      night: '会夜间痛醒',
      stool: '正常',
      diet: '咖啡、油腻、夜宵',
      mood: '压力大',
      sleep: '入睡困难',
      tongue: '舌淡红、苔薄白'
    },
    meds: ['奥美拉唑（自行服用）', '无其他长期用药'],
    allergies: '青霉素',
    history: [
      { date: '2026-11-20', title: '外院胃镜：慢性浅表性胃炎，HP 阳性' },
      { date: '2026-10-02', title: '体检：轻度脂肪肝' }
    ],
    photos: 2,
    consult: { tier: '专家门诊', doctor: '副主任医师', price: 199, minutes: 20, paid: true }
  },
  {
    id: 'c-731204',
    room: '731204',
    createdAt: Date.now() - 3 * 60 * 1000,
    status: 'waiting',
    patient: { name: '陈志远', sex: '男', age: 41, blood: 'O+', phone: '139 0000 5678', city: '上海市 徐汇区' },
    triage: {
      urgency: 'amber',
      label: '建议尽快就医',
      timing: '今天到 3 天内',
      direction: '消化性溃疡 / 幽门螺杆菌',
      dept: '消化内科',
      match: '线索匹配 76%',
      reasons: ['上腹隐痛', '餐后明显', '夜间痛', '服用阿司匹林'],
      summary: '上腹隐痛 2–3 天，餐后及夜间加重，服阿司匹林；无呕血黑便，无剧烈腹痛。'
    },
    intake: {
      chief: '上腹隐痛、餐后饱胀',
      location: '心窝（上腹正中）',
      duration: '2–3 天',
      severity: 7,
      meal: '餐后加重',
      night: '会夜间痛醒',
      stool: '偏硬',
      diet: '饮酒、辛辣',
      mood: '平稳',
      sleep: '多梦易醒',
      tongue: '舌红、苔黄腻'
    },
    meds: ['阿司匹林 100mg 每日', '白酒每周 3 次'],
    allergies: '无',
    history: [{ date: '2026-06-11', title: '社区医院：慢性胃炎，未查 HP' }],
    photos: 0,
    consult: { tier: '普通门诊', doctor: '主治医师', price: 99, minutes: 15, paid: true }
  },
  {
    id: 'c-509268',
    room: '509268',
    createdAt: Date.now() - 26 * 60 * 1000,
    status: 'waiting',
    patient: { name: '王秀兰', sex: '女', age: 58, blood: 'B−', phone: '137 0000 9012', city: '上海市 静安区' },
    triage: {
      urgency: 'green',
      label: '目前没有急症信号',
      timing: '可以先观察，但要复查',
      direction: '功能性消化不良',
      dept: '消化内科',
      match: '线索匹配 71%',
      reasons: ['早饱', '腹胀', '情绪波动', '反复 1–2 周'],
      summary: '餐后腹胀、早饱 1–2 周，情绪紧张时加重；无报警症状，体重稳定。'
    },
    intake: {
      chief: '腹胀、早饱',
      location: '脐周',
      duration: '1–2 周',
      severity: 4,
      meal: '餐后加重',
      night: '不影响睡眠',
      stool: '偏稀',
      diet: '乳制品、豆制品',
      mood: '低落 / 思虑多',
      sleep: '早醒',
      tongue: '舌淡、有齿痕'
    },
    meds: ['降压药（氨氯地平）'],
    allergies: '磺胺类',
    history: [{ date: '2026-09-08', title: '外院腹部超声：胆囊息肉 3mm' }],
    photos: 1,
    consult: { tier: '知名专家', doctor: '主任医师', price: 399, minutes: 20, paid: true }
  }
];
