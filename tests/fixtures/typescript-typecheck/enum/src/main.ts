enum Color { Red, Green }
class A { constructor(private readonly x: number) {} }
console.log(Color.Red, new A(1));
